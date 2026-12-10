"""Streaming decision service under load and under a crash.

All sessions of two consecutive days go through Kafka as the gateway would send
them. The address features are NOT taken from the warehouse: the service
computes them in Redis from the order stream (warmed with the 100 days before),
so a correct decision here also means the online features were right.

Phase A  one consumer: throughput, latency, decision accuracy vs the policy label
Phase B  two consumers in one group (two CPU cores): scaling
Phase C  crash: a consumer is SIGKILLed after producing but before committing;
         a fresh one takes over. Counts duplicates on the wire and checks that
         no action got two different decisions and no order was counted twice.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import numpy as np
from confluent_kafka import Consumer, Producer
from confluent_kafka.admin import AdminClient, NewTopic

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from shipgate.config import RESULTS  # noqa: E402
from shipgate.features import connect  # noqa: E402
from shipgate.online.featurestore import FeatureStore  # noqa: E402

BOOT = os.environ.get("KAFKA_BOOTSTRAP", "localhost:9092")
DAYS = (100, 101)


def load_stream():
    con = connect()
    df = con.execute(f"""
        SELECT s.*, t.text AS transcript FROM sessions s
        LEFT JOIN transcripts t USING (session_id)
        WHERE s.day BETWEEN {DAYS[0]} AND {DAYS[1]}
        ORDER BY s.day, s.minute_of_day, s.session_id""").fetchdf()
    warm = con.execute(f"""
        SELECT session_id, account_id, ship_addr_id, day, minute_of_day FROM sessions
        WHERE action_type='device_order' AND day >= {DAYS[0] - 31} AND day < {DAYS[0]}
        ORDER BY day, minute_of_day, session_id""").fetchall()
    comps = con.execute("SELECT DISTINCT account_id, linked_component_accounts FROM sessions").fetchdf()
    return df, warm, comps


def warm_store(ns, warm, comps):
    fs = FeatureStore(namespace=ns)
    fs.flush()
    fs.observe_orders(warm)
    fs.load_components(comps.account_id.tolist(), comps.linked_component_accounts.tolist())
    return fs


def to_msg(r: dict) -> dict:
    from shipgate.agent import clean_evidence
    ev = clean_evidence(r)
    for k in ("addr_orders_30d", "addr_accounts_30d", "linked_component_accounts"):
        ev.pop(k, None)
    def plain(v):
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return None
        return v.item() if hasattr(v, "item") else v
    ev = {k: plain(v) for k, v in ev.items()}
    m = {"idempotency_key": f"s{r['session_id']}", "session_id": int(r["session_id"]),
         "account_id": int(r["account_id"]), "action_type": r["action_type"], "evidence": ev,
         "transcript": r["transcript"] if isinstance(r["transcript"], str) else None}
    if r["action_type"] == "device_order":
        m["order"] = {"ship_addr_id": int(r["ship_addr_id"]), "day": int(r["day"]),
                      "minute_of_day": int(r["minute_of_day"])}
    return m


def make_topics(tag):
    t = {k: f"{k}-{tag}" for k in ("actions", "decisions", "dlq")}
    admin = AdminClient({"bootstrap.servers": BOOT})
    futs = admin.create_topics([NewTopic(v, num_partitions=4, replication_factor=1)
                                for v in t.values()])
    for f in futs.values():
        f.result(15)          # not waiting here let the producer auto-create 1-partition topics
    meta = admin.list_topics(timeout=10).topics
    assert all(len(meta[v].partitions) == 4 for v in t.values()), "topics not created with 4 partitions"
    return t


def partition_key(m: dict) -> str:
    """Orders to one address must be decided in event-time order, so they share a
    partition. Keying by session id spread them over partitions and let a later
    order be counted before an earlier one (4 of 8,384 features wrong in the
    first run)."""
    if m.get("order"):
        return f"addr:{m['order']['ship_addr_id']}"
    return f"acct:{m['account_id']}"


def produce(topic, msgs):
    p = Producer({"bootstrap.servers": BOOT, "linger.ms": 20, "enable.idempotence": True})
    for m in msgs:
        p.produce(topic, key=partition_key(m), value=json.dumps(m))
        p.poll(0)
    p.flush()


def consumers(topics, ns, n, group, die_after=None, port0=9200, ablate=False):
    env = dict(os.environ, SHIPGATE_ABLATE_IDEMPOTENCY="1" if ablate else "0", SHIPGATE_ACTIONS_TOPIC=topics["actions"],
               SHIPGATE_DECISIONS_TOPIC=topics["decisions"], SHIPGATE_DLQ_TOPIC=topics["dlq"])
    procs = []
    for i in range(n):
        cmd = [sys.executable, "-m", "shipgate.online.service", "--group", group,
               "--namespace", ns, "--metrics-port", str(port0 + i), "--idle-exit", "8"]
        if die_after:
            cmd += ["--die-after", str(die_after)]
        procs.append(subprocess.Popen(cmd, cwd=ROOT, env=env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.PIPE))
    return procs


def read_all(topic):
    c = Consumer({"bootstrap.servers": BOOT, "group.id": "reader-" + uuid.uuid4().hex,
                  "auto.offset.reset": "earliest"})
    c.subscribe([topic])
    out, idle = [], 0
    while idle < 6:
        ms = c.consume(1000, timeout=1)
        if not ms:
            idle += 1; continue
        idle = 0
        out += [json.loads(m.value()) for m in ms if not m.error()]
    c.close()
    return out


def score(decisions, df):
    lab = dict(zip("s" + df.session_id.astype(str), df.label_decision))
    by = {}
    for d in decisions:
        by.setdefault(d["idempotency_key"], set()).add(d["decision"])
    conflicting = sum(len(v) > 1 for v in by.values())
    correct = sum(next(iter(v)) == lab[k] for k, v in by.items() if len(v) == 1)
    return {"messages_on_wire": len(decisions), "unique_actions": len(by),
            "missing_actions": len(lab) - len(by),
            "duplicates_on_wire": len(decisions) - len(by),
            "actions_with_conflicting_decisions": conflicting,
            "decision_matches_policy_label_pct": round(100 * correct / max(len(by), 1), 3),
            "ungrounded": sum(1 for d in decisions if not d.get("grounded"))}


def features_check(fs, df):
    """Every order's served features equal the batch value: nothing double counted."""
    ords = df[df.action_type == "device_order"]
    bad, unseen = 0, []
    for r in ords.itertuples():
        h = fs.r.hmget(fs._k("seen", r.session_id), "o", "a")
        if h[0] is None:
            unseen.append(int(r.session_id)); continue
        bad += (int(h[0]), int(h[1])) != (r.addr_orders_30d, r.addr_accounts_30d)
    return {"orders_checked": int(len(ords)), "feature_mismatches": int(bad),
            "orders_never_seen_by_store": len(unseen), "unseen_sample": unseen[:5]}


def wire_feature_check(decisions, df):
    """Features each decision was actually made on, versus the batch truth."""
    truth = {f"s{r.session_id}": (r.addr_orders_30d, r.addr_accounts_30d)
             for r in df[df.action_type == "device_order"].itertuples()}
    bad = sum(1 for d in decisions if d["idempotency_key"] in truth and
              (d["online_features"]["addr_orders_30d"], d["online_features"]["addr_accounts_30d"])
              != truth[d["idempotency_key"]])
    return {"decisions_made_on_wrong_features": bad}


def run_phase(name, df, warm, comps, msgs, n_cons, die_after=None, ablate=False):
    tag = f"{name}-{uuid.uuid4().hex[:6]}"
    ns = "st" + tag
    fs = warm_store(ns, warm, comps)
    topics = make_topics(tag)
    produce(topics["actions"], msgs)
    t0 = time.time()
    procs = consumers(topics, ns, n_cons, "g-" + tag, die_after=die_after, ablate=ablate)
    killed = None
    if die_after:
        procs[0].wait()
        killed = procs[0].returncode
        t_kill = time.time()
        procs = consumers(topics, ns, n_cons, "g-" + tag, port0=9300, ablate=ablate)
    for p in procs:
        p.wait()
    wall = time.time() - t0 - 8         # minus the idle-exit wait
    dec = read_all(topics["decisions"])
    dlq = read_all(topics["dlq"])
    res = {"consumers": n_cons, "actions": len(msgs), "wall_s": round(wall, 1),
           "throughput_per_s": round(len(msgs) / wall, 1), "dlq": len(dlq), **score(dec, df)}
    ms = np.array([d["agent_ms"] for d in dec if not d.get("replayed")])
    res["agent_ms_p50"] = round(float(np.percentile(ms, 50)), 2)
    res["agent_ms_p99"] = round(float(np.percentile(ms, 99)), 2)
    if die_after:
        res["killed_after_producing"] = die_after
        res["kill_returncode"] = killed
        res["replayed_after_restart"] = sum(1 for d in dec if d.get("replayed"))
        from datetime import datetime
        after = [datetime.fromisoformat(d["decided_at"]).timestamp() for d in dec
                 if not d.get("replayed") and datetime.fromisoformat(d["decided_at"]).timestamp() > t_kill]
        res["takeover_s_kill_to_next_decision"] = round(min(after) - t_kill, 1) if after else None
    res.update(wire_feature_check(dec, df))
    if not ablate:
        res.update(features_check(fs, df))
    # Orders recorded more than once in the address windows (double counting).
    from collections import Counter
    c = Counter()
    for key in fs.r.scan_iter(f"{ns}:addr:*", count=10000):
        for m in fs.r.zrange(key, 0, -1):
            c[m.split("|")[0].split(":")[0]] += 1
    res["orders_counted_twice_in_store"] = sum(1 for v in c.values() if v > 1)
    fs.flush()
    print(name, json.dumps(res))
    return res


def main():
    phases = sys.argv[1:] or ["a", "b", "c"]
    df, warm, comps = load_stream()
    msgs = [to_msg(r) for r in df.to_dict("records")]
    out = {"days": list(DAYS), "actions": len(msgs),
           "label_mix": df.label_decision.value_counts().to_dict(),
           "warm_orders": len(warm)}
    p = RESULTS / "stream.json"
    if p.exists():
        out = {**json.loads(p.read_text()), **out}
    if "a" in phases:
        out["one_consumer"] = run_phase("a", df, warm, comps, msgs, 1)
    if "b" in phases:
        out["two_consumers"] = run_phase("b", df, warm, comps, msgs, 2)
    if "c" in phases:
        sub = df.iloc[:6000]
        out["crash_recovery"] = run_phase("c", sub, warm, comps, msgs[:6000], 1, die_after=2500)
    if "d" in phases:
        sub = df.iloc[:6000]
        out["crash_recovery_without_idempotency"] = run_phase(
            "d", sub, warm, comps, msgs[:6000], 1, die_after=2500, ablate=True)
    p.write_text(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
