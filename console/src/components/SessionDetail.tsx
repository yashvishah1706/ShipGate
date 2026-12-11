import { useState } from "react";
import { api } from "../api";
import type { SessionResult } from "../types";
import { evidenceRows, reviewError, words } from "../format";
import { LawPanel } from "./Law";

export function SessionDetail({ d, onAttested }: { d: SessionResult; onAttested: () => void }) {
  const [who, setWho] = useState("");
  const [why, setWhy] = useState("");
  const [doc, setDoc] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const submit = async (action: "approve_hold" | "reject_hold") => {
    const e = reviewError(action, why, doc);
    if (e) { setMsg({ ok: false, text: e }); return; }
    try {
      const r = await api.review(d.session_id, { reviewer: who || "unnamed", action, reason: why, cited_doc_id: doc || null });
      setMsg({ ok: true, text: `attested · seq ${r.seq} · ${r.digest.slice(0, 12)}…` });
      onAttested();
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    }
  };

  return (
    <>
      <div className="panel">
        <h2>Decision</h2>
        <div className="row" style={{ marginBottom: 8 }}>
          <span className={`pill ${d.decision}`}>{d.decision === "HOLD" ? "Held for review" : d.decision === "ALLOW" ? "Released" : "Escalated"}</span>
          <span className="dim">route: {words(d.route)}</span>
          {d.grounded ? <span className="ok">grounded</span>
            : <span className="warn">not grounded: {d.unsupported.join(", ")}</span>}
          {d.stale_citation && <span className="warn">stale citation in top 3</span>}
        </div>
        <div className="finding">{d.finding}</div>
        <div style={{ marginTop: 8 }}>{d.fired.map((r) => <span key={r} className="rule">{r}</span>)}</div>
      </div>
      {d.regulatory_basis && (d.regulatory_basis.rules.length > 0 || d.regulatory_basis.obligations.length > 0) && (
        <div className="panel"><h2>What the law says</h2><LawPanel basis={d.regulatory_basis} /></div>
      )}
      <div className="panel">
        <h2>Evidence on record</h2>
        <dl className="kv">
          {evidenceRows(d.evidence, d.recovered_markers).map(([k, v]) => (
            <div key={k} style={{ display: "contents" }}><dt>{k}</dt><dd>{v}</dd></div>
          ))}
        </dl>
      </div>
      <div className="panel">
        <h2>Thresholds — source: {d.threshold_source ?? "unknown"}
          {d.untrusted_in_top3 && <span className="warn"> (an unvouched section reached the top 3)</span>}</h2>
        <dl className="kv">
          {Object.entries(d.thresholds_recovered).map(([k, v]) => (
            <div key={k} style={{ display: "contents" }}><dt>{k}</dt><dd>{v}</dd></div>
          ))}
        </dl>
      </div>
      <div className="panel">
        <h2>Sections cited</h2>
        {d.citations.map((c) => (
          <div className="cite-block" key={c.chunk_id}>
            <div className="small">{c.doc_id} · {c.citation} · {c.status}</div>
            <div className="quote calm" style={{fontSize:14.5}}>{c.text.length > 460 ? c.text.slice(0, 460) + "…" : c.text}</div>
          </div>
        ))}
      </div>
      {d.transcript && <div className="panel"><h2>Contact transcript</h2><pre className="tr">{d.transcript}</pre></div>}
      <div className="panel">
        <h2>Reviewer decision</h2>
        <div className="row">
          <input type="text" placeholder="your name" value={who} onChange={(e) => setWho(e.target.value)} />
          <input type="text" placeholder="reason (required)" value={why} onChange={(e) => setWhy(e.target.value)} />
          <input type="text" placeholder="section relied on, e.g. POL-ORD-v3" value={doc} onChange={(e) => setDoc(e.target.value)} />
        </div>
        <div className="row" style={{ marginTop: 9 }}>
          <button className="btn primary" onClick={() => void submit("approve_hold")}>Approve hold</button>
          <button className="btn" onClick={() => void submit("reject_hold")}>Release (must cite a section)</button>
          {msg && <span className={msg.ok ? "ok" : "warn"}>{msg.text}</span>}
        </div>
        <div className="dim" style={{ marginTop: 8 }}>Both outcomes are written to the hash-chained attestation log.</div>
      </div>
    </>
  );
}
