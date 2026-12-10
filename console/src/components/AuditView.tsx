import { useEffect, useState } from "react";
import { api } from "../api";
import type { Attestation } from "../types";

export function AuditView() {
  const [a, setA] = useState<Attestation | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.attestation(25).then(setA).catch((e: Error) => setErr(e.message)); }, []);
  if (err) return <div className="empty">{err}</div>;
  if (!a) return <div className="empty">loading…</div>;
  return (
    <div className="single">
      <div className="card">
        <h2>Attestation chain</h2>
        <p className={a.chain_intact ? "ok" : "warn"}>
          {a.chain_intact ? "intact" : "BROKEN"} — {a.records_checked} records re-hashed and checked
        </p>
        <table>
          <thead><tr><th>seq</th><th>session</th><th>reviewer</th><th>action</th><th>source</th><th>digest</th></tr></thead>
          <tbody>
            {a.recent.slice().reverse().map((r) => (
              <tr key={r.seq}><td>{r.seq}</td><td>#{r.record.session_id}</td><td>{r.record.reviewer}</td><td>{r.record.action}</td><td>{r.record.source ?? "console"}</td><td><code>{r.digest.slice(0, 16)}…</code></td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
