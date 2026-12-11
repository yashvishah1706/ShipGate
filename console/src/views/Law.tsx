import { useEffect, useState } from "react";
import { real } from "../api";
import type { RegHit } from "../types";
import { daysUntil } from "../lib/words";

const SUGGESTED = [
  "Do carriers have to offer a free lock against SIM changes?",
  "Can a carrier verify a SIM change with the billing address?",
  "Must the customer be notified before a SIM change?",
  "How long must SIM change records be kept?",
  "How did the FCC respond to AT&T on notifications?",
];

function Highlight({ text, quote }: { text: string; quote: string }) {
  const i = text.indexOf(quote);
  if (i < 0 || quote.length < 20) return <p className="quote calm">{text}</p>;
  return (
    <p className="quote calm">
      {text.slice(Math.max(0, i - 220), i).replace(/^\S*\s/, i > 220 ? "…" : "")}
      <mark style={{ background: "rgba(255,181,71,.22)", color: "var(--law)", padding: "0 2px" }}>{quote}</mark>
      {text.slice(i + quote.length, i + quote.length + 260)}{i + quote.length + 260 < text.length ? "…" : ""}
    </p>
  );
}

export function Law() {
  const [q, setQ] = useState(SUGGESTED[0]!);
  const [cur, setCur] = useState(true);
  const [hits, setHits] = useState<RegHit[] | null>(null);
  const [allChanged, setAllChanged] = useState(false);
  const [changed, setChanged] = useState<Array<{ citation: string; before: string | null; now: string | null }>>([]);
  const days = daysUntil("2026-12-17");

  const ask = (text = q) => { setHits(null); real.search(text, cur).then((r) => setHits(r.items)).catch(() => setHits([])); };
  useEffect(() => { ask(); }, [cur]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { real.changed().then((r) => setChanged(r.items.filter((x) => /64\.2010\(h\)\(\d\)$|52\.37\([c-e]\)$/.test(x.citation)))).catch(() => {}); }, []);

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <div>
          <h1>Ask the FCC's SIM-swap rules</h1>
          <p className="lede">The real documents, split into paragraphs: the FCC's 98-page order (FCC 23-95), the federal
            rules it wrote (47 CFR 64.2010 and 52.37) and NIST's identity-checking guidance. Answers are quoted, never
            paraphrased, and point to the paragraph.</p>
        </div>
        <div className="panel" style={{ minWidth: 220, textAlign: "right" }}>
          <div className="num" style={{ color: "var(--hold)" }}>{days > 0 ? days : 0}</div>
          <div className="small">{days > 0 ? "days until the SIM-change rules are mandatory (Dec 17, 2026)" : "SIM-change rules mandatory since Dec 17, 2026"}</div>
        </div>
      </div>
      <div className="panel">
        <form className="row" onSubmit={(e) => { e.preventDefault(); ask(); }}>
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Question about the rules" style={{ flex: 1 }} />
          <button className="btn primary" type="submit">Find the paragraph</button>
        </form>
        <div className="row" style={{ marginTop: 10 }}>
          {SUGGESTED.map((s) => <button key={s} className="btn" style={{ fontSize: 13, padding: "6px 10px" }} onClick={() => { setQ(s); ask(s); }}>{s}</button>)}
        </div>
        <label className="small row" style={{ gap: 6, marginTop: 12 }}>
          <input type="checkbox" checked={!cur} onChange={(e) => setCur(!e.target.checked)} />
          Also search superseded versions (2025 rule text, NIST 2017)
        </label>
      </div>
      <div className="stack" style={{ marginTop: 18 }}>
        {hits === null && <p className="small">Searching…</p>}
        {hits?.length === 0 && <p className="small">No paragraph matches. Try the words the rule would use, like "port-out" or "account lock".</p>}
        {hits?.map((h, i) => (
          <div key={h.citation + (h.version ?? "")} className="panel" style={i === 0 ? { borderColor: "var(--faint)" } : undefined}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h3 style={{ margin: 0 }}><a href={h.source} target="_blank" rel="noreferrer">{h.citation}</a></h3>
              <span className={h.status === "current" ? "small ok" : "small warn"}>
                {h.status === "current" ? "in force" : `superseded${h.version ? ` (text as of ${h.version})` : ""}`}
              </span>
            </div>
            <div className="small">{h.heading}</div>
            <Highlight text={h.text} quote={h.quote} />
          </div>
        ))}
      </div>
      {changed.length > 0 && (
        <section style={{ marginTop: 34 }}>
          <h2>What changed in the rule text on November 18, 2026</h2>
          <p className="lede">In the 2025 text these paragraphs were "[Reserved]" while the paperwork side awaited
            approval. A system that indexed the old text would answer that no lock or notification is required.</p>
          <div className="stack" style={{ gap: 10 }}>
            {(allChanged ? changed : changed.slice(0, 3)).map((c) => (
              <div key={c.citation} className="grid2 panel" style={{ gap: 20 }}>
                <div><div className="small warn">2025 text</div><p className="quote calm" style={{ borderLeftColor: "var(--faint)" }}>{c.before ?? "Not in the 2025 text: covered by the reserved range."}</p></div>
                <div><div className="small ok">{c.citation}, in force</div><p className="quote">{(c.now ?? "").slice(0, 420)}{(c.now ?? "").length > 420 ? "…" : ""}</p></div>
              </div>
            ))}
          </div>
          {changed.length > 3 && <button className="btn" style={{ marginTop: 12 }} onClick={() => setAllChanged((v) => !v)}>
            {allChanged ? "Show fewer" : `Show all ${changed.length} changed paragraphs`}</button>}
        </section>
      )}
    </>
  );
}
