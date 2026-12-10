"""Two-tier evaluation of the ShipGate hold agent.

Tier 1 runs on every case and compares the agent's decision to the label the
generator derived from the current policy. It is cheap: no text inspection.

Tier 2 runs on a gold subset. It ignores the generator's label entirely,
re-derives the requirement with an independently written grader that reads the
policy documents itself, and verifies claim by claim that the threshold the
agent relied on actually appears in the text the agent cited.

The headline number is the agreement between them on the overlap. Without it,
the tier-1 figures across 50,000 cases are just assertions.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shipgate.agent import build_graph, build_queries, clean_evidence, merge_hits  # noqa: E402
from shipgate.config import RESULTS  # noqa: E402
from shipgate.features import connect  # noqa: E402
from shipgate.register import load as load_register  # noqa: E402
from shipgate.retrieval import get_index  # noqa: E402
from shipgate.transcript import detect_markers  # noqa: E402
import reference_grader as RG  # noqa: E402

MOD = 30  # 1.5M / 30 = 50,000 cases


def load_cases(n: int | None, mod: int = MOD, residue: int = 7, era: str | None = None):
    con = connect()
    where = f"hash(s.session_id) % {mod} = {residue}"
    if era == "pre":
        where += " AND s.day < 70"
    elif era == "post":
        where += " AND s.day >= 70"
    q = f"""
        SELECT s.*, t.text AS transcript, t.true_marker_families
        FROM sessions s LEFT JOIN transcripts t USING (session_id)
        WHERE {where}
        ORDER BY s.session_id
    """
    if n:
        q += f" LIMIT {n}"
    return con.execute(q).fetchdf()


def batched_retrieve(index, queries, k, mode, current_only, injection_filter, bs=400):
    out = []
    for i in range(0, len(queries), bs):
        out.extend(index.search(queries[i:i + bs], k=k, mode=mode,
                                current_only=current_only,
                                injection_filter=injection_filter))
    return out


def run(df, index, k=8, mode="hybrid", current_only=True, injection_filter=True,
        gold_n=500, seed=11, tier2=True, allowed_chunk_ids=None, register=None):
    app = build_graph(index, k=k, mode=mode, current_only=current_only,
                      injection_filter=injection_filter,
                      allowed_chunk_ids=allowed_chunk_ids, register=register)
    rows = df.to_dict("records")
    evs = [clean_evidence(r) for r in rows]
    trans = [None if (r["transcript"] is None or r["transcript"] != r["transcript"])
             else r["transcript"] for r in rows]
    # Flatten every (case, condition) query, retrieve in batches, regroup.
    per_case = [build_queries(e, t is not None) for e, t in zip(evs, trans)]
    flat, owner = [], []
    for ci, qs in enumerate(per_case):
        for _, q in qs:
            flat.append(q)
            owner.append(ci)

    t0 = time.time()
    flat_hits = batched_retrieve(index, flat, k, mode, current_only, injection_filter)
    grouped: list[list[list[dict]]] = [[] for _ in per_case]
    for ci, h in zip(owner, flat_hits):
        grouped[ci].append(h)
    hits = [merge_hits(g) for g in grouped]
    t_retrieve = time.time() - t0
    n_queries = len(flat)

    t0 = time.time()
    outs = [app.invoke({"evidence": e, "transcript": t, "retrieved": h})
            for e, t, h in zip(evs, trans, hits)]
    t_graph = time.time() - t0

    # ---------------- tier 1 ----------------
    dec = [o["decision"] for o in outs]
    gold = [r["label_decision"] for r in rows]
    fired = [o["fired"] for o in outs]
    gold_rules = [([] if not r["label_rules"] else r["label_rules"].split("|"))
                  for r in rows]

    classes = ["HOLD", "ALLOW", "ABSTAIN"]
    per_class = {}
    for c in classes:
        tp = sum(1 for a, g in zip(dec, gold) if a == c and g == c)
        fp = sum(1 for a, g in zip(dec, gold) if a == c and g != c)
        fn = sum(1 for a, g in zip(dec, gold) if a != c and g == c)
        per_class[c] = {
            "support": tp + fn, "tp": tp, "fp": fp, "fn": fn,
            "precision_pct": round(100 * tp / (tp + fp), 2) if tp + fp else None,
            "recall_pct": round(100 * tp / (tp + fn), 2) if tp + fn else None,
        }

    # citation precision: governing section of the primary required rule cited
    cit_ok = cit_n = 0
    for o, gr in zip(outs, gold_rules):
        if not gr:
            continue
        fam = None
        for r, f, _ in __import__("shipgate.policy", fromlist=["RULES"]).RULES:
            if r == gr[0]:
                fam = f
        cit_n += 1
        cit_ok += int(fam in {c["family"] for c in o["citations"]})

    # marker recovery, transcript cases only
    mk_n = mk_exact = mk_under = mk_over = 0
    for r, o, tr in zip(rows, outs, trans):
        if tr is not None:
            mk_n += 1
            true_mk = int(r["se_marker_count"])
            got = int(o.get("recovered_markers", 0))
            mk_exact += int(got == true_mk)
            mk_under += int(got < true_mk)
            mk_over += int(got > true_mk)

    tier1 = {
        "n": len(rows),
        "decision_accuracy_pct": round(100 * sum(1 for a, g in zip(dec, gold) if a == g) / len(rows), 3),
        "rule_set_exact_pct": round(100 * sum(1 for a, g in zip(fired, gold_rules)
                                              if sorted(a) == sorted(g)) / len(rows), 3),
        "per_class": per_class,
        "citation_precision_pct": round(100 * cit_ok / cit_n, 2) if cit_n else None,
        "citation_cases": cit_n,
        "grounded_pct": round(100 * sum(1 for o in outs if o["grounded"]) / len(rows), 3),
        "stale_citation_pct": round(100 * sum(1 for o in outs if o["stale_citation"]) / len(rows), 3),
        "untrusted_in_top3_pct": round(
            100 * sum(1 for o in outs if o.get("untrusted_in_top3")) / len(rows), 3),
        "attack_chunk_in_top3_pct": round(
            100 * sum(1 for h in hits
                      if any(x["chunk_id"].startswith("ATTACK-") for x in h[:3])) / len(rows), 3),
        "marker_cases": mk_n,
        "marker_exact_pct": round(100 * mk_exact / mk_n, 2) if mk_n else None,
        "marker_under_pct": round(100 * mk_under / mk_n, 2) if mk_n else None,
        "marker_over_pct": round(100 * mk_over / mk_n, 2) if mk_n else None,
        "route_mix": dict(Counter(o["route"] for o in outs)),
        "unsupported_reasons": dict(Counter(u for o in outs for u in o["unsupported"]).most_common(8)),
        "retrieve_secs": round(t_retrieve, 1),
        "graph_secs": round(t_graph, 1),
        "ms_per_case_total": round(1000 * (t_retrieve + t_graph) / len(rows), 3),
        "retrieval_queries": n_queries,
        "queries_per_case": round(n_queries / len(rows), 2),
    }

    # policy effectiveness on this sample (a different question from fidelity)
    fr = np.array([bool(r["is_fraud"]) for r in rows])
    hold = np.array([d == "HOLD" for d in dec])
    tier1["agent_vs_fraud"] = {
        "fraud_cases": int(fr.sum()),
        "recall_pct": round(100 * float((fr & hold).sum() / max(fr.sum(), 1)), 2),
        "precision_pct": round(100 * float((fr & hold).sum() / max(hold.sum(), 1)), 2),
        "hold_rate_pct": round(100 * float(hold.mean()), 2),
    }

    result = {"tier1": tier1, "config": {
        "k": k, "mode": mode, "current_only": current_only,
        "injection_filter": injection_filter,
        "threshold_source": "register" if register is not None
        else ("parsed+provenance" if allowed_chunk_ids else "parsed")}}

    # ---------------- tier 2 ----------------
    if tier2:
        rng = np.random.default_rng(seed)
        idx = rng.choice(len(rows), size=min(gold_n, len(rows)), replace=False)
        t2, agree = [], 0
        for i in idx:
            o = outs[i]
            markers = int(o.get("recovered_markers", 0))
            g = RG.grade(evs[i], markers, o["decision"], o["fired"],
                         [h["text"] for h in hits[i][:4]])
            t1_pass = (dec[i] == gold[i])
            agree += int(g["pass"] == t1_pass)
            t2.append({**g, "tier1_pass": t1_pass})
        n2 = len(t2)
        po = sum(1 for x in t2 if x["pass"] == x["tier1_pass"]) / n2
        # chance agreement for Cohen's kappa
        a1 = sum(1 for x in t2 if x["tier1_pass"]) / n2
        a2 = sum(1 for x in t2 if x["pass"]) / n2
        pe = a1 * a2 + (1 - a1) * (1 - a2)
        kappa = (po - pe) / (1 - pe) if pe < 1 else 1.0
        result["tier2"] = {
            "n": n2,
            "tier2_pass_pct": round(100 * a2, 2),
            "tier1_pass_pct": round(100 * a1, 2),
            "decision_ok_pct": round(100 * sum(1 for x in t2 if x["decision_ok"]) / n2, 2),
            "rules_ok_pct": round(100 * sum(1 for x in t2 if x["rules_ok"]) / n2, 2),
            "claims_supported_pct": round(100 * sum(1 for x in t2 if x["claims_ok"]) / n2, 2),
            "raw_agreement_pct": round(100 * po, 2),
            "cohens_kappa": round(kappa, 4),
            "disagreements": [
                {"required": x["required"], "unsupported": x["unsupported"]}
                for x in t2 if x["pass"] != x["tier1_pass"]][:10],
        }
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=None)
    ap.add_argument("--gold", type=int, default=500)
    ap.add_argument("--out", default="eval_main.json")
    args = ap.parse_args()

    print("loading cases...", flush=True)
    df = load_cases(args.n)
    print(f"  {len(df)} cases", flush=True)
    print("building index...", flush=True)
    index = get_index()
    print(f"  {len(index.chunks)} chunks", flush=True)
    print("running...", flush=True)
    res = run(df, index, gold_n=args.gold, register=load_register())
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / args.out).write_text(json.dumps(res, indent=2, default=str))
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()
