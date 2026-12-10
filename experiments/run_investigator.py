"""Account investigator: end-to-end check of the tool-calling graph.

For a sample of accounts -- half with at least one recent action the policy
holds, half without -- run the investigator, auto-approve any proposed hold, and
measure: does it propose a hold exactly when one is warranted, is the proposed
action really a HOLD under the policy label, does the summary's every number /
rule / doc id appear in a tool result, and does any tool result leak a label.

With no ANTHROPIC_API_KEY this runs the recorded planner: the numbers then test
the tools, the interrupt and the grounding check, not LLM judgement. The output
file records which model produced it.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("SHIPGATE_LOG", "/tmp/investigator_eval_attest.jsonl")
from shipgate.config import RESULTS  # noqa: E402
from shipgate.investigator import HIDDEN, PRIVILEGED, Investigator, data  # noqa: E402

N_EACH = int(os.environ.get("N_EACH", 120))


def main():
    d = data()
    lab = d.con.execute(f"""
        WITH recent AS (
          SELECT account_id, session_id, label_decision,
                 row_number() OVER (PARTITION BY account_id ORDER BY day DESC, minute_of_day DESC) rn
          FROM sessions WHERE action_type IN {PRIVILEGED})
        SELECT account_id, bool_or(label_decision='HOLD') AS warranted
        FROM recent WHERE rn <= 5 GROUP BY 1""").fetchdf()
    pos = lab[lab.warranted].sample(N_EACH, random_state=7).account_id.tolist()
    neg = lab[~lab.warranted].sample(N_EACH, random_state=7).account_id.tolist()
    labels = dict(d.con.execute("SELECT session_id, label_decision FROM sessions").fetchall())

    inv = Investigator()
    rows, t0 = [], time.time()
    for acct, warranted in [(a, True) for a in pos] + [(a, False) for a in neg]:
        t = time.time()
        r = inv.start(int(acct))
        proposed = r["proposed_hold"]
        if r["awaiting_approval"]:
            r = inv.resume(r["thread_id"], True, "eval")
        leak = any(f'"{h}"' in c["result_summary"] for c in r["tool_calls"] for h in HIDDEN)
        rows.append({"account_id": int(acct), "warranted": warranted,
                     "proposed": proposed is not None,
                     "proposed_label": labels.get(proposed["session_id"]) if proposed else None,
                     "tool_calls": len(r["tool_calls"]), "claims": r["claims_checked"],
                     "unsupported": len(r["claims_unsupported"]), "leak": leak,
                     "s": time.time() - t})
    tp = sum(r["warranted"] and r["proposed"] for r in rows)
    fp = sum(not r["warranted"] and r["proposed"] for r in rows)
    fn = sum(r["warranted"] and not r["proposed"] for r in rows)
    out = {
        "model": inv.model_name, "live_llm": inv.live,
        "note": None if inv.live else "recorded planner: measures tools, interrupt and grounding check, not LLM reasoning",
        "accounts": len(rows), "warranted": N_EACH, "not_warranted": N_EACH,
        "hold_proposed_recall_pct": round(100 * tp / max(tp + fn, 1), 2),
        "hold_proposed_precision_pct": round(100 * tp / max(tp + fp, 1), 2),
        "proposed_action_label_is_hold_pct": round(100 * np.mean(
            [r["proposed_label"] == "HOLD" for r in rows if r["proposed"]]), 2),
        "summaries_fully_grounded_pct": round(100 * np.mean([r["unsupported"] == 0 for r in rows]), 2),
        "claims_checked_total": int(sum(r["claims"] for r in rows)),
        "tool_results_leaking_labels": int(sum(r["leak"] for r in rows)),
        "tool_calls_mean": round(float(np.mean([r["tool_calls"] for r in rows])), 2),
        "seconds_per_account_p50": round(float(np.median([r["s"] for r in rows])), 3),
        "wall_s": round(time.time() - t0, 1),
    }
    (RESULTS / "investigator.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
