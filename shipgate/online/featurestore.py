"""Redis online feature store.

Two kinds of feature are served at decision time:

streaming   computed in Redis as orders arrive, in event-time order:
            addr_orders_30d    prior device orders shipped to this address in
                               the last 30 days
            addr_accounts_30d  distinct accounts behind those orders
materialised  computed in batch and loaded into Redis, read-only online:
            linked_component_accounts   size of the account's linkage
                                        component (union-find over shared
                                        payment instruments and devices)

The streaming update is one Lua script, so read-then-write is atomic per
address, and it is idempotent: a session already counted returns the features
it was given the first time instead of counting itself twice. That matters
because Kafka redelivers after a consumer crash.
"""
from __future__ import annotations

import os

import redis

REDIS_URL = os.environ.get("SHIPGATE_REDIS_URL", "redis://localhost:6380/0")
WINDOW_D = 30
MIN_PER_DAY = 1440

# KEYS[1] address order zset (member="session|account", score=event minute)
# KEYS[2] idempotency hash for this session
# ARGV: session_id, account_id, event_minute, window_start_minute, ttl_s
# Distinct accounts are counted from the window's members, so the definition
# is exactly the batch one: orders strictly before now, from window start on.
_UPDATE = """
local prior = redis.call('HMGET', KEYS[2], 'o', 'a')
if prior[1] then
  return {tonumber(prior[1]), tonumber(prior[2]), 1}
end
local now = tonumber(ARGV[3])
local lo = tonumber(ARGV[4])
local members = redis.call('ZRANGEBYSCORE', KEYS[1], lo, '(' .. now)
local seen, accts = {}, 0
for _, m in ipairs(members) do
  local a = string.match(m, '|(.+)$')
  if not seen[a] then seen[a] = true; accts = accts + 1 end
end
redis.call('ZADD', KEYS[1], now, ARGV[1] .. '|' .. ARGV[2])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', '(' .. (lo - 1440))
redis.call('HSET', KEYS[2], 'o', #members, 'a', accts)
redis.call('EXPIRE', KEYS[2], tonumber(ARGV[5]))
return {#members, accts, 0}
"""


def event_minute(day: int, minute_of_day: int) -> int:
    return int(day) * MIN_PER_DAY + int(minute_of_day)


class FeatureStore:
    def __init__(self, url: str = REDIS_URL, namespace: str = "sg"):
        self.r = redis.Redis.from_url(url, decode_responses=True)
        self.ns = namespace
        self._update = self.r.register_script(_UPDATE)

    # ---- keys
    def _k(self, *parts) -> str:
        return ":".join([self.ns, *map(str, parts)])

    def flush(self) -> int:
        n, batch = 0, []
        for key in self.r.scan_iter(f"{self.ns}:*", count=10000):
            batch.append(key)
            if len(batch) >= 5000:
                n += self.r.unlink(*batch); batch = []
        if batch:
            n += self.r.unlink(*batch)
        return n

    # ---- streaming features
    def _args(self, session_id, account_id, ship_addr_id, day, minute_of_day):
        now = event_minute(day, minute_of_day)
        start = (int(day) - WINDOW_D) * MIN_PER_DAY
        keys = [self._k("addr", ship_addr_id), self._k("seen", session_id)]
        return keys, [session_id, account_id, now, start, 60 * 60 * 24 * 45]

    def observe_order(self, session_id, account_id, ship_addr_id, day, minute_of_day):
        keys, args = self._args(session_id, account_id, ship_addr_id, day, minute_of_day)
        o, a, replay = self._update(keys=keys, args=args)
        return {"addr_orders_30d": int(o), "addr_accounts_30d": int(a), "replayed": bool(replay)}

    def observe_orders(self, rows, batch: int = 2000) -> list[dict]:
        """Pipelined version of observe_order for replay; rows are tuples."""
        out = []
        for i in range(0, len(rows), batch):
            pipe = self.r.pipeline(transaction=False)
            for row in rows[i:i + batch]:
                keys, args = self._args(*row)
                self._update(keys=keys, args=args, client=pipe)
            for o, a, rp in pipe.execute():
                out.append((int(o), int(a), bool(rp)))
        return out

    # ---- materialised features
    def load_components(self, account_ids, sizes, batch: int = 20000) -> int:
        n = 0
        for i in range(0, len(account_ids), batch):
            pipe = self.r.pipeline(transaction=False)
            for a, s in zip(account_ids[i:i + batch], sizes[i:i + batch]):
                pipe.hset(self._k("acct", a), "linked_component_accounts", int(s))
                n += 1
            pipe.execute()
        return n

    def account_features(self, account_id) -> dict:
        v = self.r.hget(self._k("acct", account_id), "linked_component_accounts")
        return {"linked_component_accounts": int(v) if v is not None else 0}

    # ---- decision idempotency
    def remember_decision(self, session_id, payload: str, ttl_s: int = 7 * 86400) -> bool:
        """True if this is the first decision for the session."""
        return bool(self.r.set(self._k("decided", session_id), payload, nx=True, ex=ttl_s))

    def decision_for(self, session_id) -> str | None:
        return self.r.get(self._k("decided", session_id))
