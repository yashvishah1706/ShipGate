import type { RegBasis } from "../types";
import { RULE_WORDS, daysUntil } from "../lib/words";

// What the law says about this decision, quoted, and what it requires the
// carrier to do for this kind of action regardless of the decision.
export function LawPanel({ basis }: { basis: RegBasis }) {
  const days = daysUntil("2026-12-17");
  return (
    <div className="stack" style={{ gap: 14 }}>
      {basis.rules.map((r) => (
        <div key={r.rule}>
          <h3>{RULE_WORDS[r.rule] ?? r.rule}</h3>
          {r.federal_rule ? (
            r.references.slice(0, 2).map((ref) => (
              <div key={ref.citation}>
                <p className="quote">{ref.quote}</p>
                <div className="cite"><a href={ref.source} target="_blank" rel="noreferrer">{ref.citation}</a></div>
              </div>
            ))
          ) : (
            <p className="small">{r.why}</p>
          )}
        </div>
      ))}
      {basis.obligations.length > 0 && (
        <div>
          <h3>Required for this kind of action, whatever the decision</h3>
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {basis.obligations.map((o) => (
              <li key={o.citation}>{o.requirement} <span className="cite">{o.citation}</span></li>
            ))}
          </ul>
          <p className="small" style={{ marginTop: 8 }}>
            {days > 0 ? `Mandatory for wireless carriers from December 17, 2026: ${days} days from today.`
              : "Mandatory for wireless carriers since December 17, 2026."}
          </p>
        </div>
      )}
    </div>
  );
}
