"""DuckDB views over the Parquet warehouse, and the policy-effectiveness analysis.

Policy fidelity and policy effectiveness are different questions:
  fidelity      -- does the agent reach the decision the policy requires
  effectiveness -- does the policy, correctly applied, catch actual fraud
This module answers the second one straight out of the warehouse.
"""
from __future__ import annotations

import json
import duckdb

from .config import WAREHOUSE, RESULTS, DATA

SESSIONS = str(WAREHOUSE / "sessions" / "**" / "*.parquet")
EVENTS = str(WAREHOUSE / "events" / "**" / "*.parquet")
TRANSCRIPTS = str(WAREHOUSE / "transcripts" / "**" / "*.parquet")
DIM = str(WAREHOUSE / "dim")


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("PRAGMA threads=2")
    con.execute(f"CREATE VIEW sessions AS SELECT * FROM read_parquet('{SESSIONS}', hive_partitioning=true)")
    con.execute(f"CREATE VIEW events AS SELECT * FROM read_parquet('{EVENTS}', hive_partitioning=true)")
    con.execute(f"CREATE VIEW transcripts AS SELECT * FROM read_parquet('{TRANSCRIPTS}', hive_partitioning=true)")
    for t in ("stores", "reps", "accounts", "addresses"):
        con.execute(f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{DIM}/{t}.parquet')")
    return con


def analyse() -> dict:
    con = connect()
    out: dict = {}

    out["scale"] = con.execute("""
        SELECT (SELECT count(*) FROM sessions)   AS sessions,
               (SELECT count(*) FROM events)     AS events,
               (SELECT count(*) FROM transcripts) AS transcripts,
               (SELECT count(DISTINCT account_id) FROM sessions) AS accounts_seen,
               (SELECT count(DISTINCT day) FROM sessions) AS days
    """).fetchdf().to_dict("records")[0]

    # Policy effectiveness: of the fraud planted, how much does a correctly
    # applied policy hold? And of the holds, how much is actually fraud?
    out["policy_effectiveness_overall"] = con.execute("""
        SELECT
          sum(CASE WHEN is_fraud AND label_decision='HOLD' THEN 1 ELSE 0 END) AS tp,
          sum(CASE WHEN NOT is_fraud AND label_decision='HOLD' THEN 1 ELSE 0 END) AS fp,
          sum(CASE WHEN is_fraud AND label_decision<>'HOLD' THEN 1 ELSE 0 END) AS fn,
          round(100.0*sum(CASE WHEN is_fraud AND label_decision='HOLD' THEN 1 ELSE 0 END)
                /nullif(sum(CASE WHEN is_fraud THEN 1 ELSE 0 END),0),2) AS recall_pct,
          round(100.0*sum(CASE WHEN is_fraud AND label_decision='HOLD' THEN 1 ELSE 0 END)
                /nullif(sum(CASE WHEN label_decision='HOLD' THEN 1 ELSE 0 END),0),2) AS precision_pct,
          round(100.0*sum(CASE WHEN label_decision='HOLD' THEN 1 ELSE 0 END)/count(*),2) AS hold_rate_pct
        FROM sessions
    """).fetchdf().to_dict("records")[0]

    out["policy_effectiveness_by_type"] = con.execute("""
        SELECT fraud_type,
               count(*) AS n,
               sum(CASE WHEN label_decision='HOLD' THEN 1 ELSE 0 END) AS held,
               round(100.0*sum(CASE WHEN label_decision='HOLD' THEN 1 ELSE 0 END)/count(*),2) AS recall_pct
        FROM sessions WHERE is_fraud GROUP BY 1 ORDER BY n DESC
    """).fetchdf().to_dict("records")

    out["drift"] = con.execute("""
        SELECT CASE WHEN day < 70 THEN 'pre_drift' ELSE 'post_drift' END AS era,
               fraud_type,
               count(*) AS n,
               round(100.0*sum(CASE WHEN label_decision='HOLD' THEN 1 ELSE 0 END)/count(*),2) AS recall_pct
        FROM sessions WHERE is_fraud GROUP BY 1,2 ORDER BY 2,1 DESC
    """).fetchdf().to_dict("records")

    # The surface metric that stays quiet: overall hold rate by era.
    out["surface_metric_by_era"] = con.execute("""
        SELECT CASE WHEN day < 70 THEN 'pre_drift' ELSE 'post_drift' END AS era,
               count(*) AS sessions,
               round(100.0*sum(CASE WHEN label_decision='HOLD' THEN 1 ELSE 0 END)/count(*),3) AS hold_rate_pct,
               round(avg(se_marker_count),4) AS mean_se_markers
        FROM sessions GROUP BY 1 ORDER BY 1 DESC
    """).fetchdf().to_dict("records")

    out["rule_mix"] = con.execute("""
        SELECT label_rules, count(*) AS n
        FROM sessions WHERE label_decision='HOLD'
        GROUP BY 1 ORDER BY n DESC LIMIT 12
    """).fetchdf().to_dict("records")

    # Insider view: the thing account-level monitoring cannot see.
    out["insider_top_reps"] = con.execute("""
        SELECT s.rep_id,
               count(*) AS sim_changes,
               round(avg(s.rep_distance_mi),0) AS mean_distance_mi,
               sum(CASE WHEN s.is_fraud THEN 1 ELSE 0 END) AS fraud_sessions,
               r.compromised
        FROM sessions s JOIN reps r ON r.rep_id = s.rep_id
        WHERE s.action_type='sim_change' AND s.rep_id >= 0
        GROUP BY 1,5 HAVING count(*) >= 5
        ORDER BY fraud_sessions DESC, sim_changes DESC LIMIT 10
    """).fetchdf().to_dict("records")

    out["address_concentration"] = con.execute("""
        SELECT ship_addr_id,
               count(*) AS orders,
               count(DISTINCT account_id) AS accounts,
               sum(CASE WHEN is_fraud THEN 1 ELSE 0 END) AS fraud_orders
        FROM sessions WHERE action_type='device_order'
        GROUP BY 1 ORDER BY orders DESC LIMIT 8
    """).fetchdf().to_dict("records")

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "warehouse_analysis.json").write_text(json.dumps(out, indent=2, default=str))
    return out


if __name__ == "__main__":
    print(json.dumps(analyse(), indent=2, default=str))
