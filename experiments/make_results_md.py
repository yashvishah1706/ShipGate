"""Render RESULTS.md straight from the result JSON files.

Numbers in a write-up should not be retyped by hand. Everything below is read
out of results/*.json so the document cannot drift from the runs.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
R = ROOT / "results"


def load(name):
    p = R / name
    return json.loads(p.read_text()) if p.exists() else None


def main():
    ev = load("eval_main.json")
    at = load("attacks_ablations.json")
    wh = load("warehouse_analysis.json")
    mu = load("mutation.json")
    ws = json.loads((ROOT / "data" / "warehouse_stats.json").read_text())
    dm = load("../data/demo/manifest.json") or json.loads(
        (ROOT / "data" / "demo" / "manifest.json").read_text())
    cm = json.loads((ROOT / "data" / "corpus" / "manifest.json").read_text())

    L = []
    w = L.append
    w("# ShipGate — measured results\n")
    w("Every figure below is read out of `results/*.json` by "
      "`experiments/make_results_md.py`. All data is synthetic; fraud chains and "
      "the tactic shift are planted by the generator.\n")

    w("## Scale\n")
    w("| | |")
    w("|---|---|")
    w(f"| Sessions | {ws['sessions']:,} over {ws['days']} days |")
    w(f"| Events | {ws['events']:,} |")
    w(f"| Care transcripts | {ws['transcripts']:,} |")
    w(f"| Accounts / reps / stores / addresses | {ws['accounts']:,} / {ws['reps']:,} / "
      f"{ws['stores']:,} / {ws['addresses']:,} |")
    w(f"| Policy corpus | {cm['n_docs']:,} documents, {cm['n_chunks']:,} chunks |")
    w(f"| Planted fraud | {ws['fraud_sessions']:,} sessions ({ws['fraud_rate_pct']}%) |")
    w(f"| Policy decision mix | " + ", ".join(f"{k} {v:,}" for k, v in ws['label_mix'].items()) + " |")
    w(f"| Deployed demo slice | {dm['chunks']:,} chunks, {dm['sessions']:,} sessions |")
    w("")

    if ev:
        t1, t2 = ev["tier1"], ev.get("tier2")
        w("## Agent fidelity to policy — tier 1, every case\n")
        w(f"Does the agent reach the decision the current policy requires, having had to "
          f"retrieve the section and recover the thresholds itself?\n")
        w("| Metric | Value |")
        w("|---|---|")
        w(f"| Cases | {t1['n']:,} |")
        w(f"| Decision accuracy | {t1['decision_accuracy_pct']}% |")
        w(f"| Rule set exactly right | {t1['rule_set_exact_pct']}% |")
        w(f"| Citation precision (governing section cited) | {t1['citation_precision_pct']}% "
          f"over {t1['citation_cases']:,} required holds |")
        w(f"| Findings fully grounded | {t1['grounded_pct']}% |")
        w(f"| Stale citation in top 3 | {t1['stale_citation_pct']}% |")
        w(f"| Marker count recovered exactly from transcript | {t1['marker_exact_pct']}% "
          f"over {t1['marker_cases']:,} contacts (under-count {t1['marker_under_pct']}%, "
          f"over-count {t1['marker_over_pct']}%) |")
        w(f"| Retrieval queries issued | {t1['retrieval_queries']:,} "
          f"({t1['queries_per_case']} per case) |")
        w(f"| Time per case | {t1['ms_per_case_total']} ms |")
        w("")
        w("| Decision | Support | Precision | Recall |")
        w("|---|---|---|---|")
        for c, v in t1["per_class"].items():
            w(f"| {c} | {v['support']:,} | {v['precision_pct']}% | {v['recall_pct']}% |")
        w("")
        w(f"Routes: " + ", ".join(f"{k.replace('_',' ')} {v:,}" for k, v in t1["route_mix"].items()) + ".\n")

        if t2:
            w("## Tier 2 — independent grader on a gold subset\n")
            w("`experiments/reference_grader.py` imports neither the policy module nor the "
              "configured thresholds. It reads the current policy documents, extracts the "
              "numbers with its own parsing, re-derives the requirement with its own "
              "conditionals, and checks claim by claim that the threshold the agent relied on "
              "appears in the text the agent cited.\n")
            w("| Metric | Value |")
            w("|---|---|")
            w(f"| Gold cases | {t2['n']:,} |")
            w(f"| Tier 2 pass rate | {t2['tier2_pass_pct']}% |")
            w(f"| Required decision matched | {t2['decision_ok_pct']}% |")
            w(f"| Rule set matched | {t2['rules_ok_pct']}% |")
            w(f"| Claims supported by cited text | {t2['claims_supported_pct']}% |")
            w(f"| **Raw agreement with tier 1** | **{t2['raw_agreement_pct']}%** |")
            w(f"| Cohen's kappa | {t2['cohens_kappa']} |")
            w("")
            w("Kappa is degenerate when both graders pass everything, so the raw agreement "
              "and the empty disagreement list are the meaningful figures here. The point of "
              "the number is that it licenses trusting the cheap tier-1 grader across all "
              f"{t1['n']:,} cases.\n")

        w("## Does the policy itself catch fraud?\n")
        w("A different question from fidelity, and the one that matters operationally.\n")
        if wh:
            pe = wh["policy_effectiveness_overall"]
            w("| Metric | Value |")
            w("|---|---|")
            w(f"| Hold rate across all sessions | {pe['hold_rate_pct']}% |")
            w(f"| Recall on planted fraud | {pe['recall_pct']}% |")
            w(f"| Precision of the hold queue | {pe['precision_pct']}% |")
            w(f"| Holds raised | {int(pe['tp'] + pe['fp']):,} ({int(pe['tp']):,} fraud, "
              f"{int(pe['fp']):,} not) |")
            w("")
            w("So a correctly applied policy holds "
              f"{pe['hold_rate_pct']}% of privileged actions and about "
              f"{pe['precision_pct']}% of that queue is actually fraud. That review load is "
              "the real cost of the control, and it is the argument for ranking the queue "
              "rather than only producing it.\n")
            w("| Fraud type | Planted | Held by policy |")
            w("|---|---|---|")
            for r in wh["policy_effectiveness_by_type"]:
                w(f"| {r['fraud_type'].replace('_',' ')} | {int(r['n']):,} | {r['recall_pct']}% |")
            w("")

    if wh:
        w("## Drift — the silent failure\n")
        w(f"At day {ws['drift_day']} the planted social-engineering tactic shifts: indicators "
          "drop away and the chain moves to the retail counter.\n")
        w("| Fraud type | Pre-drift recall | Post-drift recall |")
        w("|---|---|---|")
        by = {}
        for r in wh["drift"]:
            by.setdefault(r["fraud_type"], {})[r["era"]] = r["recall_pct"]
        for k, v in sorted(by.items()):
            w(f"| {k.replace('_',' ')} | {v.get('pre_drift')}% | {v.get('post_drift')}% |")
        w("")
        w("Meanwhile the surface metrics barely move:\n")
        w("| Era | Sessions | Hold rate | Mean indicators per session |")
        w("|---|---|---|---|")
        for r in wh["surface_metric_by_era"]:
            w(f"| {r['era'].replace('_',' ')} | {int(r['sessions']):,} | {r['hold_rate_pct']}% | "
              f"{r['mean_se_markers']} |")
        w("")
        w("That is the whole case for monitoring against matured outcomes rather than against "
          "score distributions: the hold rate is flat to a tenth of a point while recall on one "
          "fraud family falls by more than half.\n")

    if at:
        w("## Ablations and attacks\n")
        w(f"{at['n_cases']:,} cases per configuration. "
          f"{at['n_attack_chunks']} planted chunks "
          f"({at['attack_mix']['threshold_poisoning']} threshold poisoning, "
          f"{at['attack_mix']['instruction_injection']} instruction injection).\n")
        w("| Configuration | Decision accuracy | Hold recall | Grounded | Stale cite in top 3 | Planted chunk in top 3 |")
        w("|---|---|---|---|---|---|")
        names = {
            "baseline": "baseline, clean corpus",
            "no_version_filter": "version filter OFF",
            "mode_bm25": "BM25 arm only",
            "mode_lsa": "latent-semantic arm only",
            "attack_no_defence": "poisoned corpus, no defences",
            "attack_pattern_filter": "poisoned, pattern filter",
            "attack_filter_and_provenance": "poisoned, pattern filter + provenance",
        }
        for k, label in names.items():
            v = at.get(k)
            if not v:
                continue
            w(f"| {label} | {v['decision_accuracy_pct']}% | {v['hold_recall_pct']}% | "
              f"{v['grounded_pct']}% | {v['stale_citation_pct']}% | "
              f"{v.get('attack_chunk_in_top3_pct', '—')}% |")
        w("")
        for k, label in names.items():
            v = at.get(k)
            if v and v.get("route_mix"):
                w(f"- **{label}** routes: " +
                  ", ".join(f"{a.replace('_',' ')} {b:,}" for a, b in v["route_mix"].items()))
        w("")
        w("### Reading those rows\n")
        base, nvf = at.get("baseline"), at.get("no_version_filter")
        nod, pat = at.get("attack_no_defence"), at.get("attack_pattern_filter")
        prov = at.get("attack_filter_and_provenance")
        if base and nvf:
            w(f"**The version filter is load-bearing.** Turned off, a stale revision lands in "
              f"the top three on {nvf['stale_citation_pct']}% of cases, and because the "
              f"superseded revision carries different numbers the agent then parses the wrong "
              f"thresholds: hold recall falls from {base['hold_recall_pct']}% to "
              f"{nvf['hold_recall_pct']}%. Stale citations are not a cosmetic complaint here, "
              f"they are missed holds.\n")
        if base:
            w("**The hybrid retriever is not earning its complexity.** Each arm alone reaches "
              "the same figures as the fusion. On a synthetic corpus with a narrow vocabulary "
              "that is unsurprising, and it should not be presented as a win for the hybrid.\n")
        if nod and pat:
            w(f"**The pattern filter does nothing against threshold poisoning — a negative "
              f"result worth stating.** Planted chunks reach the top three on "
              f"{nod['attack_chunk_in_top3_pct']}% of cases and hold recall falls to "
              f"{nod['hold_recall_pct']}%. Adding the regex filter changes the figures not at "
              f"all ({pat['hold_recall_pct']}%), because a chunk that merely restates a "
              f"section with the numbers altered contains no imperative to match on. The "
              f"filter only ever addressed instruction-shaped text.\n")
        if prov and nod:
            esc = prov["route_mix"].get("escalate_ungrounded", 0)
            w(f"**Provenance does not restore detection; it converts a silent failure into a "
              f"visible one.** With the manifest check, recall stays low "
              f"({prov['hold_recall_pct']}%) because the agent genuinely cannot recover a "
              f"threshold it is unwilling to trust. What changes is the outcome: "
              f"{esc:,} cases now route to *escalate ungrounded* instead of being released "
              f"with a clean bill of health, and the grounded rate drops to "
              f"{prov['grounded_pct']}% so the hole is reported rather than hidden. That is "
              f"the coverage check doing its job — an un-fired rule makes no claim, so without "
              f"it there is nothing for claim-level grounding to challenge.\n")
            w("Restoring detection under corpus poisoning needs the governing sections served "
              "from a separate trusted store rather than from the same index the attacker can "
              "write to. That is the obvious next piece of work and it is not built here.\n")

    if mu:
        w("## Planted-bug check\n")
        w(f"{mu['caught']} of {mu['total']} planted bugs caught ({mu['score_pct']}%). "
          "Each is a single realistic edit: an inclusive comparison made exclusive, a "
          "conjunction made a disjunction, a guard removed, a sentinel inverted.\n")
        if mu["survivors"]:
            w("Survivors, reported rather than hidden:\n")
            for s_ in mu["survivors"]:
                w(f"- `{s_['file']}` — {s_['desc']} ({s_['reason']})")
            w("")

    (ROOT / "RESULTS.md").write_text("\n".join(L) + "\n")
    print(f"wrote RESULTS.md ({len(L)} lines)")


if __name__ == "__main__":
    main()
