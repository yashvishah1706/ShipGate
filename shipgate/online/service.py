"""Kafka decision service.

privileged-actions --> [online features from Redis] --> [LangGraph agent]
                   --> decisions          (one per idempotency key)
                   --> decisions-dlq      (malformed input or an agent failure)

Delivery is at-least-once: offsets are committed only after the decision has
been produced and flushed, so a crash between "decided" and "committed" means
the message comes back. Redis makes that safe: the decision is remembered by
idempotency key, and a redelivered action is answered with the same decision
instead of being decided -- and counted into the address features -- again.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import time
from datetime import datetime, timezone

from confluent_kafka import Consumer, Producer, TopicPartition
from prometheus_client import start_http_server

from . import metrics as M
from .featurestore import FeatureStore

BOOT = os.environ.get("KAFKA_BOOTSTRAP", "localhost:9092")
ACTIONS = os.environ.get("SHIPGATE_ACTIONS_TOPIC", "privileged-actions")
DECISIONS = os.environ.get("SHIPGATE_DECISIONS_TOPIC", "decisions")
DLQ = os.environ.get("SHIPGATE_DLQ_TOPIC", "decisions-dlq")


def kafka_conf(**extra) -> dict:
    """Plaintext locally; SASL_SSL when credentials are in the environment."""
    c = {"bootstrap.servers": BOOT, **extra}
    if os.environ.get("KAFKA_SASL_USER"):
        c.update({"security.protocol": "SASL_SSL", "sasl.mechanisms": "PLAIN",
                  "sasl.username": os.environ["KAFKA_SASL_USER"],
                  "sasl.password": os.environ["KAFKA_SASL_PASS"]})
    return c


SERVED_ONLINE = ("addr_orders_30d", "addr_accounts_30d", "linked_component_accounts")


def build_agent():
    from ..agent import build_graph
    from ..register import load as load_register
    from ..frozen_index import load_policy_index
    from ..config import DATA
    chunks = [json.loads(l) for l in open(DATA / "demo" / "chunks.jsonl")]
    index = load_policy_index(chunks)
    return build_graph(index, allowed_chunk_ids={c["chunk_id"] for c in chunks},
                       register=load_register())


class DecisionService:
    def __init__(self, group: str = "shipgate-decider", namespace: str = "sg",
                 fs: FeatureStore | None = None, agent=None, die_after: int | None = None):
        self.fs = fs or FeatureStore(namespace=namespace)
        self.agent = agent or build_agent()
        self.consumer = Consumer(kafka_conf(**{
            "group.id": group, "enable.auto.commit": False,
            "auto.offset.reset": "earliest", "max.poll.interval.ms": 300000,
            # A crashed consumer's partitions move after this long without a
            # heartbeat. Lower means faster takeover and more false rebalances.
            "session.timeout.ms": int(os.environ.get("KAFKA_SESSION_TIMEOUT_MS", 10000))}))
        self.producer = Producer(kafka_conf(**{"enable.idempotence": True, "acks": "all",
                                               "linger.ms": 5}))
        self.die_after = die_after
        self.poll_s = float(os.environ.get("SHIPGATE_POLL_S", 0.01))
        self.n = self.holds = 0
        self.running = True

    # ---- one action
    def enrich(self, a: dict) -> dict:
        ev = dict(a["evidence"])
        for k in SERVED_ONLINE:          # never trust the caller for these
            ev.pop(k, None)
        t = time.perf_counter()
        o = a.get("order")
        if a["action_type"] == "device_order" and o:
            f = self.fs.observe_order(a["session_id"], a["account_id"], o["ship_addr_id"],
                                      o["day"], o["minute_of_day"])
            ev["addr_orders_30d"], ev["addr_accounts_30d"] = f["addr_orders_30d"], f["addr_accounts_30d"]
        ev.update(self.fs.account_features(a["account_id"]))
        M.FEATURE_LATENCY.observe(time.perf_counter() - t)
        return ev

    # Ablation switch for the crash experiment only: shows what idempotency buys.
    NO_IDEMPOTENCY = os.environ.get("SHIPGATE_ABLATE_IDEMPOTENCY") == "1"

    def decide(self, a: dict) -> dict:
        key = a["idempotency_key"]
        if self.NO_IDEMPOTENCY:
            import uuid
            key = f"{key}:{uuid.uuid4().hex}"
            a = {**a, "session_id": f"{a['session_id']}:{uuid.uuid4().hex[:6]}"}
        prior = self.fs.decision_for(key)
        if prior:
            M.REPLAYS.inc()
            d = json.loads(prior)
            d["replayed"] = True
            return d
        ev = self.enrich(a)
        t = time.perf_counter()
        out = self.agent.invoke({"evidence": ev, "transcript": a.get("transcript")})
        dt = time.perf_counter() - t
        M.DECISION_LATENCY.observe(dt)
        d = {"idempotency_key": a["idempotency_key"], "session_id": a["session_id"],
             "decision": out["decision"], "fired": out["fired"],
             "citations": [{"chunk_id": c["chunk_id"], "doc_id": c.get("doc_id")}
                           for c in out["citations"]],
             "threshold_source": out.get("threshold_source"),
             "grounded": bool(out["grounded"]),
             "online_features": {k: ev.get(k) for k in SERVED_ONLINE},
             "decided_at": datetime.now(timezone.utc).isoformat(),
             "agent_ms": round(dt * 1000, 2), "replayed": False}
        if not self.fs.remember_decision(key, json.dumps(d)):  # key may be ablated
            # Another consumer decided it first (rebalance race): use theirs.
            M.REPLAYS.inc()
            d = json.loads(self.fs.decision_for(key)); d["replayed"] = True
            return d
        M.DECISIONS.labels(d["decision"], str(d["threshold_source"])).inc()
        for r in d["fired"]:
            M.RULES_FIRED.labels(r).inc()
        if not d["grounded"]:
            M.UNGROUNDED.inc()
        self.n += 1
        self.holds += d["decision"] == "HOLD"
        M.HOLD_RATE.set(self.holds / self.n)
        return d

    def _dlq(self, msg, reason: str, err: str):
        M.DLQ.labels(reason).inc()
        self.producer.produce(DLQ, key=msg.key(), value=json.dumps(
            {"reason": reason, "error": err[:500], "raw": msg.value().decode(errors="replace")[:4000]}))

    # ---- loop
    def run(self, idle_exit_s: float | None = None, batch: int = 100):
        def on_assign(c, parts):
            M.ASSIGNED.set(len(parts))

        def on_revoke(c, parts):
            M.ASSIGNED.set(0)

        self.consumer.subscribe([ACTIONS], on_assign=on_assign, on_revoke=on_revoke)
        handled, last, start = 0, time.time(), time.time()
        while self.running:
            # consume() waits until it has `batch` messages or the timeout passes.
            # With 0.5 s here the first end-to-end run had a 653 ms p50 through
            # the gateway: at 16 requests in flight a batch never fills, so every
            # action waited out the timeout. Decide what has arrived instead.
            msgs = self.consumer.consume(batch, timeout=self.poll_s)
            if not msgs:
                # Idle exit is for batch runs; it only counts once this process
                # has had work, so a consumer still waiting for a rebalance
                # (e.g. after another one crashed) does not give up early.
                if idle_exit_s and handled and time.time() - last > idle_exit_s:
                    break
                if idle_exit_s and not handled and time.time() - start > 120:
                    break
                continue
            last = time.time()
            for m in msgs:
                if m.error():
                    continue
                try:
                    a = json.loads(m.value())
                    for f in ("idempotency_key", "session_id", "account_id", "action_type", "evidence"):
                        if f not in a:
                            raise ValueError(f"missing {f}")
                except Exception as e:
                    self._dlq(m, "malformed", repr(e)); continue
                try:
                    d = self.decide(a)
                except Exception as e:
                    self._dlq(m, "agent_error", repr(e)); continue
                self.producer.produce(DECISIONS, key=m.key(), value=json.dumps(d))
                handled += 1
                if self.die_after and handled >= self.die_after:
                    # Crash after producing, before committing: the worst moment.
                    self.producer.flush()
                    os.kill(os.getpid(), signal.SIGKILL)
            self.producer.flush()
            self.consumer.commit(asynchronous=False)
            self._lag()
        self.consumer.close()

    def _lag(self):
        try:
            for tp in self.consumer.assignment():
                lo, hi = self.consumer.get_watermark_offsets(tp, cached=True)
                pos = self.consumer.position([tp])[0].offset
                if hi >= 0 and pos >= 0:
                    M.CONSUMER_LAG.labels(str(tp.partition)).set(hi - pos)
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", default="shipgate-decider")
    ap.add_argument("--namespace", default="sg")
    ap.add_argument("--metrics-port", type=int, default=int(os.environ.get("METRICS_PORT", 9108)))
    ap.add_argument("--idle-exit", type=float, default=None)
    ap.add_argument("--die-after", type=int, default=None)
    args = ap.parse_args()
    start_http_server(args.metrics_port)
    svc = DecisionService(group=args.group, namespace=args.namespace, die_after=args.die_after)
    signal.signal(signal.SIGTERM, lambda *_: setattr(svc, "running", False))
    svc.run(idle_exit_s=args.idle_exit)


if __name__ == "__main__":
    main()
