"""End to end through every running piece, watched by a real Prometheus.

  HTTP client -> Spring Boot gateway -> Kafka -> Python decider (Redis features,
  LangGraph agent) -> Kafka -> gateway -> HTTP response

1. load: day-102 actions posted through the gateway at fixed concurrency;
   enforcement checked against the policy label
2. retry storm: 300 of them re-posted with the same Idempotency-Key
3. decider stopped: actions keep arriving; the gateway must fail closed, and the
   ShipGateGatewayFailingClosed alert must go pending then firing in Prometheus
Prometheus scrapes both services throughout; recording rules are read back.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from shipgate.config import RESULTS  # noqa: E402
from shipgate.features import connect  # noqa: E402
from shipgate.online.featurestore import FeatureStore  # noqa: E402

sys.path.insert(0, str(ROOT / "experiments"))
from run_stream import to_msg  # noqa: E402

GW = "http://localhost:8081"
PROM = "http://localhost:9090"
PROM_DIR = Path("/home/claude/infra/prom/prometheus-3.5.0.linux-amd64")
DAY = 102
N = int(os.environ.get("E2E_N", 3000))
CONC = 16


def wait_http(url, t=90):
    end = time.time() + t
    while time.time() < end:
        try:
            if httpx.get(url, timeout=2).status_code < 500:
                return True
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError(f"{url} did not come up")


def prom(q):
    r = httpx.get(f"{PROM}/api/v1/query", params={"query": q}, timeout=10).json()
    return r["data"]["result"]


def main():
    con = connect()
    df = con.execute(f"""SELECT s.*, t.text AS transcript FROM sessions s
        LEFT JOIN transcripts t USING (session_id) WHERE s.day = {DAY}
        ORDER BY s.minute_of_day, s.session_id LIMIT {N}""").fetchdf()
    warm = con.execute(f"""SELECT session_id, account_id, ship_addr_id, day, minute_of_day FROM sessions
        WHERE action_type='device_order' AND day >= {DAY - 31} AND day < {DAY}
        ORDER BY day, minute_of_day, session_id""").fetchall()
    comps = con.execute("SELECT DISTINCT account_id, linked_component_accounts FROM sessions").fetchdf()
    # Fresh topics: the decider starts a new consumer group from the earliest
    # offset, and leftover messages from an earlier run would be re-decided
    # first while new requests wait (runs 2-4 of this experiment did exactly that).
    from confluent_kafka.admin import AdminClient, NewTopic
    admin = AdminClient({"bootstrap.servers": "localhost:9092"})
    names = ["privileged-actions", "decisions", "decisions-dlq"]
    existing = [t for t in names if t in admin.list_topics(timeout=10).topics]
    if existing:
        for f in admin.delete_topics(existing).values():
            f.result(15)
        time.sleep(3)
    for f in admin.create_topics([NewTopic(t, num_partitions=4, replication_factor=1) for t in names]).values():
        f.result(15)
    fs = FeatureStore(namespace="sg")
    fs.flush()
    fs.r.delete(*fs.r.keys("sg:gw:idem:*") or ["_"])
    fs.observe_orders(warm)
    fs.load_components(comps.account_id.tolist(), comps.linked_component_accounts.tolist())

    logs = Path("/tmp/e2e"); logs.mkdir(exist_ok=True)
    # Prometheus restores pending-alert state from its TSDB on restart, which
    # made one run's alert appear to fire before its `for:` window. Start clean.
    import shutil
    shutil.rmtree(logs / "tsdb", ignore_errors=True)
    procs = {}
    procs["decider"] = subprocess.Popen([sys.executable, "-m", "shipgate.online.service",
                                         "--group", f"e2e-{int(time.time())}", "--metrics-port", "9108"],
                                        cwd=ROOT, stdout=open(logs / "decider.log", "w"), stderr=subprocess.STDOUT)
    procs["gateway"] = subprocess.Popen(["java", "-Xmx384m", "-jar", str(ROOT / "gateway/target/gateway-3.0.0.jar"),
                                         f"--spring.kafka.consumer.group-id=gw-{int(time.time())}"],
                                        stdout=open(logs / "gateway.log", "w"), stderr=subprocess.STDOUT)
    procs["prometheus"] = subprocess.Popen([str(PROM_DIR / "prometheus"),
                                            f"--config.file={ROOT / 'deploy/prometheus/prometheus.yml'}",
                                            f"--storage.tsdb.path={logs / 'tsdb'}", "--web.listen-address=:9090"],
                                           cwd=ROOT / "deploy/prometheus",
                                           stdout=open(logs / "prom.log", "w"), stderr=subprocess.STDOUT)
    try:
        wait_http(f"{GW}/actuator/health"); wait_http("http://localhost:9108/metrics"); wait_http(f"{PROM}/-/ready")
        # Gateway health is DOWN until its decisions listener has partitions.
        end = time.time() + 90
        while httpx.get(f"{GW}/actuator/health").json().get("status") != "UP":
            if time.time() > end:
                raise RuntimeError("gateway never became ready")
            time.sleep(1)
        # ...and the decider is ready once it owns partitions. Without this
        # wait the first ~95 requests arrived during the consumer-group join and
        # failed closed after 2 s.
        end = time.time() + 90
        while True:
            txt = httpx.get("http://localhost:9108/metrics").text
            line = next((l for l in txt.splitlines() if l.startswith("shipgate_decider_assigned_partitions")), "x 0")
            if float(line.split()[-1]) > 0:
                break
            if time.time() > end:
                raise RuntimeError("decider never got partitions")
            time.sleep(0.5)

        msgs = [to_msg(r) for r in df.to_dict("records")]
        labels = dict(zip(df.session_id, df.label_decision))
        client = httpx.Client(base_url=GW, timeout=10)

        def post(m, key=None):
            body = {"sessionId": m["session_id"], "accountId": m["account_id"],
                    "actionType": m["action_type"], "evidence": m["evidence"], "order": m.get("order")}
            t = time.perf_counter()
            r = client.post("/v1/actions", json=body, headers={"Idempotency-Key": key or m["idempotency_key"]})
            return r.status_code, r.json(), (time.perf_counter() - t) * 1000

        out = {"requests": len(msgs), "concurrency": CONC}
        # 1. load
        t0 = time.time()
        with ThreadPoolExecutor(CONC) as ex:
            res = list(ex.map(post, msgs))
        wall = time.time() - t0
        ms = np.array([r[2] for r in res])
        enf = [r[1]["enforcement"] for r in res]
        want = {"ALLOW": "PROCEED", "HOLD": "HELD_FOR_REVIEW", "ABSTAIN": "ESCALATED"}
        match = sum(e == want[labels[m["session_id"]]] for e, m in zip(enf, msgs))
        out["load"] = {"wall_s": round(wall, 1), "requests_per_s": round(len(msgs) / wall, 1),
                       "latency_ms_p50": round(float(np.percentile(ms, 50)), 1),
                       "latency_ms_p95": round(float(np.percentile(ms, 95)), 1),
                       "latency_ms_p99": round(float(np.percentile(ms, 99)), 1),
                       "enforcement_counts": {k: enf.count(k) for k in set(enf)},
                       "enforcement_matches_policy_label_pct": round(100 * match / len(msgs), 3),
                       "fail_closed": enf.count("HELD_PENDING_DECISION"),
                       "fail_closed_request_index_range": [min([i for i, e in enumerate(enf) if e == "HELD_PENDING_DECISION"], default=None),
                                                           max([i for i, e in enumerate(enf) if e == "HELD_PENDING_DECISION"], default=None)]}
        # 2. retry storm
        retry = msgs[:300]
        with ThreadPoolExecutor(CONC) as ex:
            rr = list(ex.map(post, retry))
        first = {m["idempotency_key"]: r[1]["enforcement"] for m, r in zip(msgs[:300], res[:300])}
        out["retry_storm"] = {"retries": len(rr),
                              "answered_from_store": sum(bool(r[1].get("replayed")) for r in rr),
                              "same_enforcement_as_first": sum(r[1]["enforcement"] == first[m["idempotency_key"]]
                                                               for m, r in zip(retry, rr)),
                              "latency_ms_p50": round(float(np.percentile([r[2] for r in rr], 50)), 1)}
        time.sleep(12)
        out["prometheus_during_load"] = {
            "targets_up": {r["metric"]["job"]: r["value"][1] for r in prom("up")},
            "decisions_total": {r["metric"]["decision"]: r["value"][1]
                                for r in prom("sum by (decision) (shipgate_decisions_total)")},
            "hold_ratio_rate5m": prom("shipgate:hold_ratio:rate5m")[0]["value"][1] if prom("shipgate:hold_ratio:rate5m") else None,
            "decision_p99_s_rate5m": prom("shipgate:decision_latency_seconds:p99_5m")[0]["value"][1] if prom("shipgate:decision_latency_seconds:p99_5m") else None,
            "gateway_p99_s_rate5m": prom("shipgate:gateway_latency_seconds:p99_5m")[0]["value"][1] if prom("shipgate:gateway_latency_seconds:p99_5m") else None,
            "gateway_replays": prom("sum(shipgate_gateway_idempotent_replays_total)")[0]["value"][1],
        }
        # 3. decider down -> fail closed -> alert
        procs["decider"].send_signal(signal.SIGTERM); procs["decider"].wait(30)
        extra = [to_msg(r) for r in con.execute(f"""SELECT s.*, NULL AS transcript FROM sessions s
                 WHERE s.day = {DAY + 1} ORDER BY minute_of_day LIMIT 120""").fetchdf().to_dict("records")]
        fc, states, t_start = [], [], time.time()
        for i, m in enumerate(extra):
            fc.append(post(m)[1]["enforcement"])
            alerts = httpx.get(f"{PROM}/api/v1/alerts").json()["data"]["alerts"]
            st = next((a["state"] for a in alerts if a["labels"]["alertname"] == "ShipGateGatewayFailingClosed"), "inactive")
            if not states or states[-1][1] != st:
                states.append((round(time.time() - t_start, 1), st))
            if st == "firing":
                break
        out["decider_down"] = {"requests": len(fc), "fail_closed": fc.count("HELD_PENDING_DECISION"),
                               "proceeded_without_decision": fc.count("PROCEED"),
                               "alert_state_transitions_s": states}
        (RESULTS / "e2e.json").write_text(json.dumps(out, indent=2))
        print(json.dumps(out, indent=2))
    finally:
        for p in procs.values():
            if p.poll() is None:
                p.terminate()
        for p in procs.values():
            try:
                p.wait(20)
            except Exception:
                p.kill()


if __name__ == "__main__":
    main()
