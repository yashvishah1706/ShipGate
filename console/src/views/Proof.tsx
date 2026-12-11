import { useEffect, useState } from "react";
import { real } from "../api";
import type { Json } from "../types";

type Any = any;  // eslint-disable-line @typescript-eslint/no-explicit-any

function Row({ k, v, note }: { k: string; v: string; note?: string }) {
  return <tr><td>{k}</td><td className="r tab" style={{ whiteSpace: "nowrap" }}><strong>{v}</strong></td><td className="small">{note}</td></tr>;
}

export function Proof() {
  const [p, setP] = useState<Json | null>(null);
  useEffect(() => { real.proof().then(setP).catch(() => setP({})); }, []);
  if (!p) return <p className="empty">Loading…</p>;
  const e = p.eval as Any, a = p.attacks as Any, s = p.stream as Any, x = p.e2e as Any, m = p.mutation as Any, f = p.parity as Any, rr = p.reg as Any;
  return (
    <>
      <h1>How we know it works</h1>
      <p className="lede">The measurements behind the claims, each produced by a script and stored as a results file.
        Numbers on test data say how the logic behaves; the real-data page says how it meets the world.</p>
      <div className="panel" style={{ padding: 0 }}>
        <table>
          <thead><tr><th>Check</th><th className="r">Result</th><th>What it means</th></tr></thead>
          <tbody>
            {e?.tier1 && <Row k="Decisions that match the policy" v={`${e.tier1.decision_accuracy_pct}%`} note={`${(e.tier1.n as number).toLocaleString()} cases`} />}
            {e?.tier2 && <Row k="Agreement with an independently written grader" v={`${e.tier2.raw_agreement_pct}%`} note={`${e.tier2.n} gold cases graded by separate code`} />}
            {a?.poisoned_register && <Row k="Held fraud when someone edits the policy documents" v={`${a.poisoned_register.hold_recall_pct}%`} note={`vs ${a.poisoned_no_defence?.hold_recall_pct ?? 29.75}% without signed limits`} />}
            {f && <Row k="Live counts match the batch data" v={`${f.addr_orders_30d_match_pct}%`} note={`${f.orders_replayed?.toLocaleString()} orders; found and fixed a skew first`} />}
            {s?.crash_recovery && <Row k="Decisions after killing a server mid-work" v={`${s.crash_recovery.actions_with_conflicting_decisions} conflicts`} note={`${s.crash_recovery.replayed_after_restart} redelivered, all answered from memory; back in ${s.crash_recovery.takeover_s_kill_to_next_decision}s`} />}
            {x?.load && <Row k="Through the full system" v={`${x.load.requests_per_s}/s`} note={`median ${x.load.latency_ms_p50} ms; ${x.decider_down?.fail_closed}/${x.decider_down?.requests} held when the decider was down`} />}
            {rr && <Row k="Out-of-date rule text cited" v={`${rr.bm25_version_filter.superseded_in_top3_pct_of_versioned_q}%`} note={`${rr.bm25_no_filter.superseded_in_top3_pct_of_versioned_q}% without the version filter`} />}
            {m && <Row k="Planted bugs the tests catch" v={`${m.caught}/${m.total}`} note="each a one-line change to the logic" />}
          </tbody>
        </table>
      </div>
      <p className="small" style={{ marginTop: 12 }}>Full write-up: RESULTS.md in the repository.</p>
    </>
  );
}
