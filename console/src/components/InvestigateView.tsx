import { useEffect, useState } from "react";
import { ACTION_WORDS } from "../lib/words";

const TOOL_WORDS: Record<string, string> = {
  get_account: "Looked up the account",
  get_recent_actions: "Listed recent SIM changes, transfers and orders",
  get_account_events: "Read the account's event history",
  get_address_activity: "Checked who else ships to the delivery address",
  get_linked_accounts: "Found accounts sharing a card or device",
  evaluate_action: "Ran ShipGate on one action",
  search_policy: "Looked up the governing policy section",
  place_hold: "Proposed a hold (needs your approval)",
};
import { api } from "../api";
import type { Investigation } from "../types";

export function InvestigateView() {
  const [acct, setAcct] = useState("");
  const [inv, setInv] = useState<Investigation | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [reviewer, setReviewer] = useState("");
  const [examples, setExamples] = useState<Array<{ account_id: number; note: string; action_type: string }>>([]);
  useEffect(() => { api.investigateExamples().then((r) => setExamples(r.items)).catch(() => {}); }, []);

  const run = async (given?: string) => {
    const id = Number(given ?? acct);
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
    <div className="">
      <h1>Investigate an account</h1>
      <p className="lede">An agent works through one account the way an analyst would: profile, recent actions,
        events, delivery addresses, linked accounts, and a ShipGate decision on each action. It can only read,
        except for one tool, placing a hold, which stops and waits for you.</p>
      <div className="panel">
        <h2>Which account?</h2>
        {examples.length > 0 && (
          <div className="row" style={{ marginBottom: 12 }}>
            {examples.map((e) => (
              <button key={e.account_id} className="btn" style={{ fontSize: 13 }}
                      onClick={() => { setAcct(String(e.account_id)); void run(String(e.account_id)); }}>
                {e.account_id} <span className="small">({ACTION_WORDS[e.action_type] ?? e.action_type}, {e.note})</span>
              </button>
            ))}
          </div>
        )}
        <div className="row">
          <input type="number" placeholder="account id" value={acct} onChange={(e) => setAcct(e.target.value)} />
          <button className="btn primary" disabled={busy} onClick={() => void run()}>Investigate</button>
        </div>
        <div className="dim" style={{ marginTop: 8 }}>
          The agent calls read-only tools over the account's records. Placing a hold is the one tool that
          changes anything, and it pauses for your approval.
        </div>
        {err && <p className="warn">{err}</p>}
      </div>
      {inv && (
        <>
          <div className="panel">
            <h2>Summary — {inv.live_llm ? `live model: ${inv.model}` : `recorded model (${inv.model}), not a live LLM call`}</h2>
            <p className="finding">{inv.summary}</p>
            {!inv.awaiting_approval && (<p className={inv.claims_unsupported.length ? "warn" : "ok"}>
              {inv.claims_checked} factual claims checked against tool results;{" "}
              {inv.claims_unsupported.length ? `unsupported: ${inv.claims_unsupported.join("; ")}` : "all supported"}
            </p>)}
          </div>
          <div className="panel">
            <h2>What the agent did, in order</h2>
            <ol style={{ margin: 0, paddingLeft: 0, listStyle: "none" }}>
              {inv.tool_calls.map((t, i) => (
                <li key={i} style={{ display: "grid", gridTemplateColumns: "28px 1fr", gap: 10, padding: "10px 0", borderBottom: "1px solid var(--line)" }}>
                  <span className="small tab" style={{ paddingTop: 2 }}>{i + 1}</span>
                  <div>
                    <div>{TOOL_WORDS[t.tool] ?? t.tool} <span className="small">{Object.values(t.args).filter((v) => typeof v !== "string" || v.length < 40).join(", ")}</span></div>
                    <div className="small" style={{ wordBreak: "break-word" }}>{t.result_summary}</div>
                  </div>
                </li>
              ))}
            </ol>
          </div>
          {inv.awaiting_approval && inv.proposed_hold && (
            <div className="panel">
              <h2>Approval needed</h2>
              <p>The agent proposes holding session #{inv.proposed_hold.session_id} under <span className="rule">{inv.proposed_hold.rule}</span>.</p>
              <div className="row">
                <input type="text" placeholder="your name" value={reviewer} onChange={(e) => setReviewer(e.target.value)} />
                <button className="btn primary" disabled={busy} onClick={() => void decide(true)}>Approve hold</button>
                <button className="btn" disabled={busy} onClick={() => void decide(false)}>Decline</button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
