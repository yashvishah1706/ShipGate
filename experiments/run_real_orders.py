"""Real order traffic through the full pipeline.

40,077 real orders from a real UK online retailer (UCI Online Retail II,
Dec 2009 - Dec 2011: 4,300 named customers plus guest checkouts, values from
pennies to £168k) go through Kafka -> Redis online features -> the LangGraph
decision agent, exactly as a device order would.

The store has no fraud labels and no addresses, so two things are added, and
labelled as added:
  - each named customer ships to one home address; a guest order to its own;
    the address counts as "just added" at the customer's first order, which is
    what real new-customer behaviour looks like to a new-address rule;
  - 800 attack chains (SIM swaps, port-outs, reshipping rings, insider and
    lock-bypass) taken from ShipGate's chain library are transplanted onto real
    customers at random points in the real timeline, keeping each chain's own
    evidence and its shared drop addresses.

What this measures that the synthetic warehouse cannot: how often real,
legitimate ordering -- big wholesale first orders, repeat buyers, bursts --
gets held (the false-hold rate on real traffic), and whether attacks are still
caught when they sit inside real traffic instead of generated background.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "experiments"))
from run_stream import consumers, make_topics, produce, read_all  # noqa: E402
from shipgate.agent import clean_evidence  # noqa: E402
from shipgate.config import DATA, RESULTS  # noqa: E402
from shipgate.features import connect  # noqa: E402
from shipgate.online.featurestore import FeatureStore  # noqa: E402

RETAIL = Path("/home/claude/realdata/raw/online_retail_ii.parquet")
GBP_USD = 1.27          # fixed rate, stated; the shape of the values is what matters
N_CHAINS = int(os.environ.get("N_CHAINS", 800))
SERVED = ("addr_orders_30d", "addr_accounts_30d", "linked_component_accounts")


def plain(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    return v.item() if hasattr(v, "item") else v


def real_orders() -> pd.DataFrame:
    d = pd.read_parquet(RETAIL)
    d = d[~d.invoice.str.startswith("C") & (d.quantity > 0) & (d.price > 0)].copy()
    d["line"] = d.quantity * d.price
    g = d.groupby("invoice").agg(customer=("customer_id", "first"), ts=("invoice_date", "first"),
                                 value_gbp=("line", "sum"), lines=("line", "size"),
                                 country=("country", "first")).reset_index()
    t0 = g.ts.min().normalize()
    g["day"] = (g.ts - t0).dt.days
    g["minute_of_day"] = g.ts.dt.hour * 60 + g.ts.dt.minute
    g = g.sort_values(["ts", "invoice"]).reset_index(drop=True)
    named = g.customer.notna()
    g["account_id"] = np.where(named, 50_000_000 + g.customer.fillna(0).astype(int), 0)
    guest_ix = np.arange(len(g))
    g.loc[~named, "account_id"] = 60_000_000 + guest_ix[~named]
    g["ship_addr_id"] = np.where(named, 70_000_000 + g.customer.fillna(0).astype(int),
                                 75_000_000 + guest_ix)
    first = g.groupby("account_id").ts.transform("min")
    g["addr_age_h"] = (g.ts - first).dt.total_seconds() / 3600
    return g


def real_msgs(g: pd.DataFrame) -> list[dict]:
    out = []
    for r in g.itertuples():
        ev = {"action_type": "device_order", "channel": "online", "day": int(r.day),
              "order_value_usd": round(float(r.value_gbp) * GBP_USD, 2),
              "ship_addr_added_h_before": round(float(r.addr_age_h), 2),
              "ship_addr_was_new": bool(r.addr_age_h == 0)}
        out.append({"idempotency_key": f"real-{r.invoice}", "session_id": f"real-{r.invoice}",
                    "account_id": int(r.account_id), "action_type": "device_order",
                    "evidence": ev, "transcript": None,
                    "order": {"ship_addr_id": int(r.ship_addr_id), "day": int(r.day),
                              "minute_of_day": int(r.minute_of_day)},
                    "_t": (int(r.day), int(r.minute_of_day)), "_kind": "real", "_label": "ALLOW"})
    return out


def transplanted(g: pd.DataFrame, rng: random.Random) -> tuple[list[dict], dict]:
    con = connect()
    chains = con.execute("SELECT DISTINCT chain_id FROM sessions WHERE is_fraud ORDER BY chain_id").fetchall()
    pick = rng.sample([c[0] for c in chains], N_CHAINS)
    con.register("pick", pd.DataFrame({"chain_id": pick}))
    rows = con.execute("""SELECT s.*, t.text AS transcript FROM sessions s JOIN pick USING (chain_id)
                          LEFT JOIN transcripts t USING (session_id) WHERE s.is_fraud""").fetchdf()
    victims = [int(a) for a in g[g.account_id < 60_000_000].account_id.unique()]
    rng.shuffle(victims)
    vi = iter(victims)
    acct_map, comp = {}, {}
    mule = iter(range(90_000_000, 91_000_000))
    span = int(g.day.max())
    msgs = []
    for cid, ch in rows.groupby("chain_id"):
        start = rng.randint(31, span - 5)
        shift = start - int(ch.day.min())
        for r in ch.to_dict("records"):
            # Reshipping rings run on mule accounts the ring controls: they get new
            # account ids and keep their linkage. Every other chain hijacks a real
            # customer, whose account is not linked to anything before the attack,
            # so no linkage size is attached to it (attaching one made the victim's
            # whole two-year history look ring-linked in the first run).
            if r["fraud_type"] == "reshipping":
                a = acct_map.setdefault(r["account_id"], next(mule))
                comp[a] = int(r["linked_component_accounts"] or 0)
            else:
                a = acct_map.setdefault(r["account_id"], next(vi))
            ev = {k: plain(v) for k, v in clean_evidence(r).items() if k not in SERVED}
            day = int(r["day"]) + shift
            ev["day"] = day
            m = {"idempotency_key": f"atk-{r['session_id']}", "session_id": f"atk-{r['session_id']}",
                 "account_id": a, "action_type": r["action_type"], "evidence": ev,
                 "transcript": r["transcript"] if isinstance(r["transcript"], str) else None,
                 "_t": (day, int(r["minute_of_day"])), "_kind": r["fraud_type"],
                 "_chain": int(cid), "_label": r["label_decision"]}
            if r["action_type"] == "device_order":
                m["order"] = {"ship_addr_id": 80_000_000 + int(r["ship_addr_id"]), "day": day,
                              "minute_of_day": int(r["minute_of_day"])}
            msgs.append(m)
    return msgs, comp


def main():
    rng = random.Random(11)
    g = real_orders()
    real = real_msgs(g)
    atk, comp = transplanted(g, rng)
    allm = sorted(real + atk, key=lambda m: m["_t"])
    meta = {m["idempotency_key"]: {k: m[k] for k in ("_kind", "_label", "_chain") if k in m} for m in allm}
    wire = [{k: v for k, v in m.items() if not k.startswith("_")} for m in allm]

    tag = f"real-{uuid.uuid4().hex[:6]}"
    ns = "rl" + tag
    fs = FeatureStore(namespace=ns)
    fs.flush()
    fs.load_components(list(comp), list(comp.values()))
    topics = make_topics(tag)
    produce(topics["actions"], wire)
    t0 = time.time()
    procs = consumers(topics, ns, 2, "g-" + tag)
    for p in procs:
        p.wait()
    wall = time.time() - t0 - 8
    dec = {d["idempotency_key"]: d for d in read_all(topics["decisions"])}
    fs.flush()

    real_keys = [k for k, v in meta.items() if v["_kind"] == "real"]
    held_real = [k for k in real_keys if dec.get(k, {}).get("decision") == "HOLD"]
    by_rule = Counter(r for k in held_real for r in dec[k]["fired"])
    vals = {m["idempotency_key"]: m["evidence"]["order_value_usd"] for m in real}
    new_cust = {m["idempotency_key"] for m in real if m["evidence"]["ship_addr_was_new"]}
    chains = defaultdict(list)
    for k, v in meta.items():
        if v["_kind"] != "real":
            chains[(v["_kind"], v["_chain"])].append(k)
    caught = Counter(); total = Counter()
    for (kind, _), ks in chains.items():
        total[kind] += 1
        caught[kind] += any(dec.get(k, {}).get("decision") == "HOLD" for k in ks)
    atk_keys = [k for k, v in meta.items() if v["_kind"] != "real"]
    agree = np.mean([dec.get(k, {}).get("decision") == meta[k]["_label"] for k in atk_keys])
    out = {
        "real_orders": len(real_keys), "named_customers": int(g.customer.nunique()),
        "real_period": [str(g.ts.min().date()), str(g.ts.max().date())],
        "real_order_value_usd_median": round(float(np.median(list(vals.values()))), 2),
        "real_order_value_usd_max": round(float(max(vals.values())), 2),
        "attack_chains_injected": len(chains), "attack_actions_injected": len(atk_keys),
        "actions_total": len(wire), "decided": len(dec), "consumers": 2,
        "wall_s": round(wall, 1), "throughput_per_s": round(len(wire) / wall, 1),
        "real_orders_held": len(held_real),
        "real_false_hold_rate_pct": round(100 * len(held_real) / len(real_keys), 3),
        "real_holds_by_rule": dict(by_rule),
        "real_holds_that_were_first_orders": sum(k in new_cust for k in held_real),
        "real_held_value_usd_median": round(float(np.median([vals[k] for k in held_real])), 2) if held_real else None,
        "chains_caught_by_type": {k: f"{caught[k]}/{total[k]}" for k in total},
        "chain_recall_pct": round(100 * sum(caught.values()) / sum(total.values()), 2),
        "injected_actions_matching_policy_label_pct": round(100 * float(agree), 2),
        "ungrounded": sum(1 for d in dec.values() if not d.get("grounded")),
        "note": "real orders are assumed legitimate (the source has no fraud labels); addresses and attacks are added",
    }
    (RESULTS / "real_orders.json").write_text(json.dumps(out, indent=2))
    # a replay file for the console's live view: real orders + attacks, with decisions
    sample, n_real = [], 0
    for m in allm:
        d = dec.get(m["idempotency_key"])
        if d and m["_kind"] == "real":
            n_real += 1
        # every attack, and one in four real orders whatever their decision, so
        # the replay shows the real false-hold rate
        if d and (m["_kind"] != "real" or n_real % 4 == 0):
            sample.append({"key": m["idempotency_key"], "kind": m["_kind"], "action_type": m["action_type"],
                           "day": m["_t"][0], "minute": m["_t"][1], "account_id": m["account_id"],
                           "value_usd": m["evidence"].get("order_value_usd"),
                           "decision": d["decision"], "fired": d["fired"],
                           "citations": [c["doc_id"] for c in d["citations"]][:3],
                           "online_features": d.get("online_features"), "agent_ms": d.get("agent_ms")})
    (DATA / "real").mkdir(exist_ok=True)
    with open(DATA / "real" / "replay.jsonl", "w") as f:
        for s in sample:
            f.write(json.dumps(s) + "\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
