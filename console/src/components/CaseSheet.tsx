import { useEffect, useState } from "react";
import { real } from "../api";
import type { ReplayCase, ReplayItem } from "../types";
import { ACTION_WORDS, DECISION_WORDS, KIND_WORDS, RULE_WORDS, usd } from "../lib/words";
import { LawPanel } from "./Law";

export function CaseSheet({ item, onClose }: { item: ReplayItem; onClose: () => void }) {
  const [c, setC] = useState<ReplayCase | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    setC(null); setErr(null);
    real.replayCase(item.key).then(setC).catch((e: Error) => setErr(e.message));
  }, [item.key]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);

  const f = item.online_features;
  return (
    <aside className="sheet" aria-label="Decision detail">
      <button className="close" onClick={onClose}>Close</button>
      <div className="small">{KIND_WORDS[item.kind] ?? item.kind}</div>
      <h1 style={{ fontSize: 26 }}>{ACTION_WORDS[item.action_type] ?? item.action_type}
        {item.value_usd ? `, ${usd(item.value_usd)}` : ""}</h1>
      <div className="row" style={{ margin: "6px 0 18px" }}>
        <span className={`pill ${item.decision}`}>{DECISION_WORDS[item.decision]}</span>
        <span className="small">decided in {item.agent_ms?.toFixed(1)} ms</span>
      </div>
      {item.fired.length > 0 ? (
        <section style={{ marginBottom: 20 }}>
          <h2>Why</h2>
          {item.fired.map((r) => <p key={r} style={{ margin: "0 0 6px" }}>{RULE_WORDS[r]} <span className="cite">({r})</span></p>)}
        </section>
      ) : (
        <p className="small">No rule fired. Every check passed.</p>
      )}
      <section style={{ marginBottom: 20 }}>
        <h2>What the system knew</h2>
        <dl className="kv">
          <dt>Account</dt><dd>{item.account_id}</dd>
          <dt>Day of the run</dt><dd>{item.day}</dd>
          {f && <><dt>Orders to this address, last 30 days</dt><dd>{f.addr_orders_30d ?? 0}</dd>
            <dt>Different accounts using this address</dt><dd>{f.addr_accounts_30d ?? 0}</dd>
            <dt>Accounts linked by card or device</dt><dd>{f.linked_component_accounts ?? 0}</dd></>}
          <dt>Company policy sections cited</dt><dd>{item.citations.join(", ") || "none"}</dd>
        </dl>
        <p className="small">Counts come live from Redis as the orders stream in, not from a batch table.</p>
      </section>
      <section>
        <h2>What the law says</h2>
        {err && <p className="warn">{err}</p>}
        {!c && !err && <p className="small">Loading the regulation…</p>}
        {c && (c.regulatory_basis.rules.length || c.regulatory_basis.obligations.length
          ? <LawPanel basis={c.regulatory_basis} />
          : <p className="small">Nothing in the FCC SIM-swap rules applies to a released order.</p>)}
      </section>
    </aside>
  );
}
