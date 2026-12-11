"""Linked groups among ShipGate's own test carrier accounts, for the 3D rings page.

The IEEE-CIS rings cannot be published (Kaggle licence), so the deployed site
shows these instead: test accounts joined when they share a payment card or a
device. They are clearly labelled as test data on the page.

    python -m shipgate.real.test_rings   ->  data/demo/test_rings.json
"""
from __future__ import annotations

import json
import duckdb

from ..config import DATA

OUT = DATA / "demo" / "test_rings.json"
W = DATA / "warehouse"


def build(n_fraud: int = 30, n_clean: int = 10) -> list[dict]:
    con = duckdb.connect()
    con.execute(f"CREATE VIEW accounts AS SELECT * FROM read_parquet('{W}/dim/accounts.parquet')")
    con.execute(f"CREATE VIEW sessions AS SELECT * FROM read_parquet('{W}/sessions/**/*.parquet', hive_partitioning=true)")
    con.execute("""CREATE TEMP TABLE per_acct AS
        SELECT account_id, count(*) AS tx, count(*) FILTER (WHERE is_fraud) AS fraud,
               coalesce(sum(order_value_usd), 0) AS amount,
               count(*) FILTER (WHERE label_decision = 'HOLD') AS held,
               any_value(fraud_type) FILTER (WHERE is_fraud) AS fraud_type
        FROM sessions GROUP BY account_id""")
    groups = con.execute("""
        SELECT a.component_id, count(*) AS holders, sum(coalesce(p.fraud,0)) AS fraud, sum(coalesce(p.tx,0)) AS tx
        FROM accounts a LEFT JOIN per_acct p USING (account_id)
        WHERE a.component_accounts >= 4 GROUP BY 1""").fetchall()
    # Mix of group sizes (4 to 9 accounts), most fraud first within each size.
    by_size: dict[int, list] = {}
    for g in sorted([g for g in groups if g[2] > 0], key=lambda g: (-g[2], g[0])):
        by_size.setdefault(g[1], []).append(g)
    fraud, i = [], 0
    while len(fraud) < n_fraud and any(len(v) > i for v in by_size.values()):
        fraud += [v[i] for _, v in sorted(by_size.items(), reverse=True) if len(v) > i]
        i += 1
    fraud = sorted(fraud[:n_fraud], key=lambda g: (-g[2], -g[1], g[0]))
    clean = sorted([g for g in groups if g[2] == 0 and g[3] > 0], key=lambda g: (-g[1], g[0]))[:n_clean]
    out = []
    for cid, holders, fr, tx in fraud + clean:
        rows = con.execute("""SELECT a.account_id, a.payment_instrument_id, a.device_fp_id, a.tenure_days,
                                     coalesce(p.tx,0), coalesce(p.fraud,0), coalesce(p.amount,0),
                                     coalesce(p.held,0), p.fraud_type
                              FROM accounts a LEFT JOIN per_acct p USING (account_id)
                              WHERE a.component_id = ? ORDER BY a.account_id""", [cid]).fetchall()
        nodes = [{"id": int(r[0]), "tx": int(r[4]), "fraud": int(r[5]), "amount": round(float(r[6]), 2),
                  "held": int(r[7]), "tenure_days": int(r[3]),
                  "fraud_type": (r[8] or "").replace("_", " ")} for r in rows]
        # One link from each account to the first account holding the same card
        # (or device): a readable star instead of every pair, same groups.
        edges = []
        for col, via in ((1, "payment"), (2, "device")):
            first: dict = {}
            # card links hang off the first account, device links off the last,
            # so the two kinds of link do not draw on top of each other
            for r in (rows if via == "payment" else rows[::-1]):
                k = r[col]
                if k is None:
                    continue
                if k in first:
                    edges.append({"a": int(first[k]), "b": int(r[0]), "via": via})
                else:
                    first[k] = r[0]
        out.append({"id": int(cid), "holders": int(holders), "fraud_transactions": int(fr),
                    "transactions": int(tx), "nodes": nodes, "edges": edges})
    return out


if __name__ == "__main__":
    rings = build()
    OUT.write_text(json.dumps(rings, separators=(",", ":")))
    print(f"wrote {OUT}: {len(rings)} groups, {sum(r['holders'] for r in rings)} accounts, "
          f"{sum(len(r['edges']) for r in rings)} links, {sum(1 for r in rings if r['fraud_transactions'])} with fraud")
