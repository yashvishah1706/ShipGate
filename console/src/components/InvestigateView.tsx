import { useState } from "react";
import { api } from "../api";
import type { Investigation } from "../types";

export function InvestigateView() {
  const [acct, setAcct] = useState("");
  const [inv, setInv] = useState<Investigation | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [reviewer, setReviewer] = useState("");

  const run = async () => {
    const id = Number(acct);
    if (!Number.isInteger(id) || id < 0) { setErr("enter an account id"); return; }
    setBusy(true); setErr(null); setInv(null);
    try { setInv(await api.investigate(id)); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  const decide = async (approve: boolean) => {
    if (!inv) return;
    setBusy(true);
    try { setInv(await api.approveInvestigation(inv.thread_id, approve, reviewer || "unnamed")); }
    catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };

  return (
    <div className="single">
      <div className="card">
        <h2>Account investigation</h2>
        <div className="row">
          <input type="number" placeholder="account id" value={acct} onChange={(e) => setAcct(e.target.value)} />
          <button className="primary" disabled={busy} onClick={() => void run()}>Investigate</button>
        </div>
        <div className="dim" style={{ marginTop: 8 }}>
          The agent calls read-only tools over the account's records. Placing a hold is the one tool that
          changes anything, and it pauses for your approval.
        </div>
        {err && <p className="warn">{err}</p>}
      </div>
      {inv && (
        <>
          <div className="card">
            <h2>Summary — {inv.live_llm ? `live model: ${inv.model}` : `recorded model (${inv.model}), not a live LLM call`}</h2>
            <p className="finding">{inv.summary}</p>
            <p className={inv.claims_unsupported.length ? "warn" : "ok"}>
              {inv.claims_checked} factual claims checked against tool results;{" "}
              {inv.claims_unsupported.length ? `unsupported: ${inv.claims_unsupported.join("; ")}` : "all supported"}
            </p>
          </div>
          <div className="card">
            <h2>Tool calls</h2>
            <table>
              <thead><tr><th>#</th><th>tool</th><th>arguments</th><th>result</th></tr></thead>
              <tbody>
                {inv.tool_calls.map((t, i) => (
                  <tr key={i}><td>{i + 1}</td><td><code>{t.tool}</code></td><td><code>{JSON.stringify(t.args)}</code></td><td>{t.result_summary}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
          {inv.awaiting_approval && inv.proposed_hold && (
            <div className="card">
              <h2>Approval needed</h2>
              <p>The agent proposes holding session #{inv.proposed_hold.session_id} under <span className="rule">{inv.proposed_hold.rule}</span>.</p>
              <div className="row">
                <input type="text" placeholder="your name" value={reviewer} onChange={(e) => setReviewer(e.target.value)} />
                <button className="primary" disabled={busy} onClick={() => void decide(true)}>Approve hold</button>
                <button disabled={busy} onClick={() => void decide(false)}>Decline</button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
