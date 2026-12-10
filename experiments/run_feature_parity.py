"""Online/offline parity: Redis streaming features vs the warehouse batch values.

Replays every device order in event-time order (day, minute) through the Redis
store and compares each served value with the batch value for that session.
Any disagreement is training/serving skew: the model and the policy were
evaluated on one number and production would decide on another.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shipgate.config import RESULTS  # noqa: E402
from shipgate.features import connect  # noqa: E402
from shipgate.online.featurestore import FeatureStore  # noqa: E402


def main(limit: int | None = None):
    con = connect()
    q = """SELECT session_id, account_id, ship_addr_id, day, minute_of_day,
                  addr_orders_30d, addr_accounts_30d, linked_component_accounts,
                  label_decision, label_rules
           FROM sessions WHERE action_type='device_order'
           ORDER BY day, minute_of_day, session_id"""
    df = con.execute(q + (f" LIMIT {limit}" if limit else "")).fetchdf()
    fs = FeatureStore(namespace="parity")
    fs.flush()

    rows = list(df[["session_id", "account_id", "ship_addr_id", "day", "minute_of_day"]]
                .itertuples(index=False, name=None))
    t = time.perf_counter()
    got = fs.observe_orders(rows)
    stream_s = time.perf_counter() - t
    o = np.array([g[0] for g in got])
    a = np.array([g[1] for g in got])

    # replay the first 20k again: idempotency must return identical values
    t = time.perf_counter()
    again = fs.observe_orders(rows[:20000])
    replay_s = time.perf_counter() - t
    replay_ok = all(g[2] for g in again) and all(
        g[:2] == h[:2] for g, h in zip(again, got[:20000]))

    # materialised feature
    acc = con.execute("SELECT DISTINCT account_id, linked_component_accounts FROM sessions").fetchdf()
    fs.load_components(acc.account_id.tolist(), acc.linked_component_accounts.tolist())
    sample = df.sample(5000, random_state=1)
    comp_ok = int(sum(fs.account_features(r.account_id)["linked_component_accounts"]
                      == r.linked_component_accounts for r in sample.itertuples()))

    mo = o != df.addr_orders_30d.to_numpy()
    ma = a != df.addr_accounts_30d.to_numpy()
    bad = df[mo | ma].copy()
    bad["online_orders"] = o[mo | ma]
    # Diagnose: is every mismatch a same-day tie that batch ordered by ID?
    con.register("bad", bad[["session_id", "ship_addr_id", "day", "minute_of_day"]])
    tie = con.execute("""
        SELECT count(DISTINCT b.session_id) FROM bad b JOIN sessions s
          ON s.ship_addr_id=b.ship_addr_id AND s.day=b.day AND s.action_type='device_order'
         AND s.session_id<>b.session_id
         AND ((s.session_id<b.session_id) <> (s.minute_of_day<b.minute_of_day
              OR (s.minute_of_day=b.minute_of_day AND s.session_id<b.session_id)))
    """).fetchall()[0][0]

    # Would the policy decide differently on the online value? Run the real
    # policy on both versions of the evidence for every mismatched session.
    from shipgate.agent import clean_evidence
    from shipgate.config import CURRENT
    from shipgate.policy import evaluate
    flip = 0
    if len(bad):
        con.register("badids", bad[["session_id"]])
        full = con.execute("SELECT s.* FROM sessions s JOIN badids USING(session_id)").fetchdf()
        online = dict(zip(df.session_id[mo | ma], zip(o[mo | ma], a[mo | ma])))
        for r in full.to_dict("records"):
            ev = clean_evidence(r)
            d_batch = evaluate(ev, CURRENT)[0]
            ev["addr_orders_30d"], ev["addr_accounts_30d"] = map(int, online[r["session_id"]])
            flip += int(evaluate(ev, CURRENT)[0] != d_batch)

    out = {
        "orders_replayed": int(len(df)),
        "stream_throughput_per_s": round(len(df) / stream_s),
        "replay_20k_idempotent": bool(replay_ok),
        "replay_20k_s": round(replay_s, 2),
        "addr_orders_30d_match_pct": round(100 * (1 - mo.mean()), 4),
        "addr_accounts_30d_match_pct": round(100 * (1 - ma.mean()), 4),
        "mismatched_sessions": int(len(bad)),
        "mismatches_explained_by_same_day_ordering": int(tie),
        "decision_flips_batch_vs_online": flip,
        "linked_component_sample_match": f"{comp_ok}/5000",
        "redis_keys": int(fs.r.dbsize()),
        "redis_used_memory_mb": round(fs.r.info("memory")["used_memory"] / 2**20, 1),
    }
    (RESULTS / "feature_parity.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))
    fs.flush()


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
