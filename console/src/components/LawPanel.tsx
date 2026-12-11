import { ExternalLink, Scale } from "lucide-react";
import type { RegBasis } from "@/types";
import { RULE_WORDS, daysUntil } from "@/lib/words";
import { Badge } from "@/components/ui/badge";

export function LawQuote({ quote, citation, source }: { quote: string; citation: string; source: string }) {
  return (
    <figure className="rounded-lg border-l-2 border-hold bg-muted/40 py-3 pr-4 pl-4">
      <blockquote className="font-serif text-[15.5px] leading-relaxed">{quote}</blockquote>
      <figcaption className="mt-2 text-xs">
        <a href={source} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground">
          {citation} <ExternalLink className="size-3" />
        </a>
      </figcaption>
    </figure>
  );
}

export function LawPanel({ basis }: { basis: RegBasis }) {
  const days = daysUntil("2026-12-17");
  if (!basis.rules.length && !basis.obligations.length) {
    return <p className="text-sm text-muted-foreground">No federal SIM-swap rule applies to this action.</p>;
  }
  return (
    <div className="grid gap-5">
      {basis.rules.map((r) => (
        <div key={r.rule} className="grid gap-2">
          <div className="flex items-center gap-2 text-sm font-medium">
            <Scale className="size-4 text-muted-foreground" /> {RULE_WORDS[r.rule] ?? r.rule}
          </div>
          {r.federal_rule
            ? r.references.slice(0, 2).map((ref) => <LawQuote key={ref.citation} {...ref} />)
            : <p className="text-sm text-muted-foreground">{r.why}</p>}
        </div>
      ))}
      {basis.obligations.length > 0 && (
        <div className="rounded-lg border p-4">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-sm font-medium">Required for this kind of action, whatever the decision</span>
            {days > 0 && <Badge variant="outline" className="border-hold/40 text-hold">mandatory in {days} days</Badge>}
          </div>
          <ul className="grid gap-1.5 text-sm">
            {basis.obligations.map((o) => (
              <li key={o.citation} className="flex justify-between gap-4">
                <span>{o.requirement}</span><span className="shrink-0 text-xs text-muted-foreground">{o.citation}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
