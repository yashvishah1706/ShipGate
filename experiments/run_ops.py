"""Operational experiments: queue ranking and drift detection."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shipgate import monitor, ranker  # noqa: E402
from shipgate.config import RESULTS  # noqa: E402
from shipgate.features import connect  # noqa: E402
from shipgate.generate import DRIFT_DAY  # noqa: E402


def main():
    con = connect()
    print("loading held sessions...", flush=True)
    holds = con.execute("SELECT * FROM sessions WHERE label_decision = 'HOLD'").fetchdf()
    print(f"  {len(holds):,} holds", flush=True)

    print("ranking...", flush=True)
    rank = ranker.evaluate(holds, train_before_day=DRIFT_DAY)

    print("loading day/outcome columns for the monitor...", flush=True)
    allsess = con.execute(
        "SELECT day, is_fraud, label_decision FROM sessions").fetchdf()
    print("monitoring...", flush=True)
    mon = monitor.run(allsess, shift_day=DRIFT_DAY)

    # per-fraud-type recall, so the v1/v2 comparison is like for like
    by_type = con.execute("""
        SELECT fraud_type, count(*) AS n,
               round(100.0*sum(CASE WHEN label_decision='HOLD' THEN 1 ELSE 0 END)/count(*),2) AS recall_pct
        FROM sessions WHERE is_fraud GROUP BY 1 ORDER BY n DESC
    """).fetchdf().to_dict("records")

    overall = con.execute("""
        SELECT round(100.0*sum(CASE WHEN label_decision='HOLD' THEN 1 ELSE 0 END)/count(*),3) AS hold_rate_pct,
               round(100.0*sum(CASE WHEN is_fraud AND label_decision='HOLD' THEN 1 ELSE 0 END)
                     /nullif(sum(CASE WHEN is_fraud THEN 1 ELSE 0 END),0),2) AS recall_pct,
               round(100.0*sum(CASE WHEN is_fraud AND label_decision='HOLD' THEN 1 ELSE 0 END)
                     /nullif(sum(CASE WHEN label_decision='HOLD' THEN 1 ELSE 0 END),0),2) AS precision_pct
        FROM sessions
    """).fetchdf().to_dict("records")[0]

    per_rule = con.execute("""
        WITH e AS (
          SELECT unnest(str_split(label_rules,'|')) AS rule, is_fraud
          FROM sessions WHERE label_decision='HOLD' AND label_rules <> ''
        )
        SELECT rule, count(*) AS fires, sum(CASE WHEN is_fraud THEN 1 ELSE 0 END) AS fraud,
               round(100.0*sum(CASE WHEN is_fraud THEN 1 ELSE 0 END)/count(*),2) AS precision_pct
        FROM e GROUP BY 1 ORDER BY fires DESC
    """).fetchdf().to_dict("records")

    out = {"overall": overall, "by_fraud_type": by_type, "per_rule": per_rule,
           "ranker": rank, "monitor": mon}
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "ops.json").write_text(json.dumps(out, indent=2, default=str))
    m = {k: v for k, v in mon.items() if k != "series"}
    print(json.dumps({"overall": overall, "ranker": rank, "monitor": m},
                     indent=2, default=str))


if __name__ == "__main__":
    main()
