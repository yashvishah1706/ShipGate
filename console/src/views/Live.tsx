import { useCallback, useEffect, useRef, useState } from "react";
import { real } from "../api";
import type { ReplayItem } from "../types";
import { FlowCanvas } from "../components/FlowCanvas";
import { CaseSheet } from "../components/CaseSheet";
import { ACTION_WORDS, DECISION_WORDS, KIND_WORDS, RULE_SHORT, RULE_WORDS, usd } from "../lib/words";

export function Live() {
  const buf = useRef<ReplayItem[]>([]);
  const offset = useRef(0);
  const total = useRef(0);
  const loading = useRef(false);
  const [paused, setPaused] = useState(false);
  const [recent, setRecent] = useState<ReplayItem[]>([]);
  const [pick, setPick] = useState<ReplayItem | null>(null);
  const [counts, setCounts] = useState({ seen: 0, held: 0, realHeld: 0, real: 0, attacks: 0, attacksHeld: 0 });
  const [err, setErr] = useState<string | null>(null);
  const [heldOnly, setHeldOnly] = useState(false);

  const refill = useCallback(() => {
    if (loading.current) return;
    loading.current = true;
    real.replay(offset.current, 400).then((r) => {
      total.current = r.total;
      offset.current = (offset.current + r.items.length) % Math.max(r.total, 1);
      buf.current.push(...r.items);
    }).catch((e: Error) => setErr(e.message)).finally(() => { loading.current = false; });
  }, []);
  // Start a third of the way in: the first weeks of the store's history are all
  // first orders, which is not what a typical day looks like.
  useEffect(() => { offset.current = 3000; refill(); }, [refill]);

  const feed = useCallback(() => {
    if (buf.current.length < 150) refill();
    return buf.current.shift() ?? null;
  }, [refill]);

  const onExit = useCallback((i: ReplayItem) => {
    setCounts((c) => ({
      seen: c.seen + 1, held: c.held + (i.decision === "HOLD" ? 1 : 0),
      real: c.real + (i.kind === "real" ? 1 : 0),
      realHeld: c.realHeld + (i.kind === "real" && i.decision === "HOLD" ? 1 : 0),
      attacks: c.attacks + (i.kind !== "real" ? 1 : 0),
      attacksHeld: c.attacksHeld + (i.kind !== "real" && i.decision === "HOLD" ? 1 : 0),
    }));
    setRecent((r) => [i, ...r].slice(0, 60));
  }, []);
  const onPick = useCallback((i: ReplayItem) => setPick(i), []);
  const shown = heldOnly ? recent.filter((r) => r.decision !== "ALLOW") : recent;

  return (
    <>
      <h1>Every phone order and SIM change, checked before it happens</h1>
      <p className="lede">
        Real orders from a UK online store, with 800 fraud attacks mixed in, replayed exactly as ShipGate decided
        them. Each dot is one action. Click a dot or a row to see why it was released or held.
      </p>
      {err && <p className="warn">Could not load the replay: {err}</p>}
      <div className="panel" style={{ padding: "14px 16px 6px" }}>
        <FlowCanvas feed={feed} paused={paused} onExit={onExit} onPick={onPick} />
        <div className="row" style={{ justifyContent: "space-between", padding: "8px 2px" }}>
          <div className="row" style={{ gap: 28 }}>
            <span><span className="num" style={{ fontSize: 22 }}>{counts.seen.toLocaleString()}</span> <span className="small">checked</span></span>
            <span><span className="num" style={{ fontSize: 22, color: "var(--hold)" }}>{counts.held.toLocaleString()}</span> <span className="small">held</span></span>
            <span className="small">attacks held {counts.attacksHeld} of {counts.attacks}</span>
            <span className="small">honest orders held {counts.realHeld} of {counts.real}</span>
          </div>
          <button className="btn" onClick={() => setPaused((p) => !p)}>{paused ? "Resume" : "Pause"}</button>
        </div>
      </div>
      <div className="row" style={{ justifyContent: "space-between", margin: "26px 0 8px" }}>
        <h2 style={{ margin: 0 }}>Latest decisions</h2>
        <label className="small row" style={{ gap: 6 }}>
          <input type="checkbox" checked={heldOnly} onChange={(e) => setHeldOnly(e.target.checked)} /> Held and escalated only
        </label>
      </div>
      <div className="panel" style={{ padding: 0 }}>
        <table>
          <thead><tr><th>What</th><th>Source</th><th className="r">Value</th><th>Decision</th><th>Reason</th></tr></thead>
          <tbody>
            {shown.length === 0 && <tr><td colSpan={5} className="small">Decisions appear here as they leave the switchboard.</td></tr>}
            {shown.map((r) => (
              <tr key={r.key + r.day + r.minute} onClick={() => setPick(r)} style={{ cursor: "pointer" }}
                  tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setPick(r)}>
                <td>{ACTION_WORDS[r.action_type] ?? r.action_type}</td>
                <td className="small">{KIND_WORDS[r.kind] ?? r.kind}</td>
                <td className="r tab">{usd(r.value_usd)}</td>
                <td><span className={`pill ${r.decision}`}>{DECISION_WORDS[r.decision]}</span></td>
                <td>{r.fired.map((f) => <span key={f} className="rule" title={RULE_WORDS[f]}>{RULE_SHORT[f] ?? f}</span>)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small" style={{ marginTop: 10 }}>
        This view replays decisions recorded when the real orders were streamed through Kafka, Redis and the
        decision agent. The order history is real; delivery addresses and the attacks were added, because the
        store's data has neither.
      </p>
      {pick && <CaseSheet item={pick} onClose={() => setPick(null)} />}
    </>
  );
}
