import { useEffect, useState } from "react";
import { CalendarClock, ExternalLink, FileClock, Search } from "lucide-react";
import { real } from "@/api";
import type { RegHit } from "@/types";
import { useApi } from "@/lib/useApi";
import { daysUntil } from "@/lib/words";
import { PageHeader } from "@/components/PageHeader";
import { ErrorState, LoadingBlock } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Kbd } from "@/components/ui/kbd";

type Any = any;  // eslint-disable-line @typescript-eslint/no-explicit-any

const SUGGESTED = [
  "Do carriers have to offer a free lock against SIM changes?",
  "Can a carrier verify a SIM change with the billing address?",
  "Must the customer be notified before a SIM change?",
  "How long must SIM change records be kept?",
  "How did the FCC respond to AT&T on notifications?",
];

function Highlighted({ text, quote }: { text: string; quote: string }) {
  const i = text.indexOf(quote);
  if (i < 0 || quote.length < 20) return <p className="font-serif text-[15.5px] leading-relaxed">{text.slice(0, 700)}{text.length > 700 ? "…" : ""}</p>;
  const pre = text.slice(Math.max(0, i - 240), i), post = text.slice(i + quote.length, i + quote.length + 280);
  return (
    <p className="font-serif text-[15.5px] leading-relaxed text-muted-foreground">
      {i > 240 && "…"}{pre}<mark className="rounded-sm bg-hold/20 px-0.5 text-foreground">{quote}</mark>{post}{i + quote.length + 280 < text.length && "…"}
    </p>
  );
}

export function Law() {
  const [q, setQ] = useState(SUGGESTED[0]!);
  const [asked, setAsked] = useState(SUGGESTED[0]!);
  const [old, setOld] = useState(false);
  const hits = useApi(() => real.search(asked, !old), [asked, old]);
  const changed = useApi(() => real.changed());
  const rec = useApi(() => real.recordkeeping());
  const [all, setAll] = useState(false);
  const days = daysUntil("2026-12-17");
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "/" && document.activeElement?.tagName !== "INPUT") { e.preventDefault(); document.getElementById("lawq")?.focus(); } };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  const ch = (changed.data?.items ?? []).filter((x) => /64\.2010\(h\)\(\d\)$|52\.37\([c-e]\)$/.test(x.citation));
  const r = rec.data as Any;

  return (
    <>
      <PageHeader title="Ask the FCC's SIM-swap rules">
        The real documents, split by paragraph: the FCC's 98-page order (FCC 23-95), the rules it wrote (47 CFR 64.2010
        and 52.37) and NIST's identity guidance. Answers are quoted, never paraphrased.
      </PageHeader>
      <div className="mb-4 grid gap-4 lg:grid-cols-[1fr_300px]">
        <Card>
          <CardContent className="grid gap-3">
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setAsked(q); }}>
              <div className="relative flex-1">
                <Search className="absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
                <Input id="lawq" className="pl-8 pr-10" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Question about the rules" />
                <Kbd className="absolute top-2 right-2">/</Kbd>
              </div>
              <Button type="submit">Find the paragraph</Button>
            </form>
            <div className="flex flex-wrap gap-2">
              {SUGGESTED.map((s) => <Button key={s} variant="secondary" size="sm" className="h-auto py-1 text-xs" onClick={() => { setQ(s); setAsked(s); }}>{s}</Button>)}
            </div>
            <div className="flex items-center gap-2">
              <Switch id="old" checked={old} onCheckedChange={setOld} />
              <Label htmlFor="old" className="text-sm font-normal text-muted-foreground">Include superseded text (2025 rule text, NIST 2017)</Label>
            </div>
          </CardContent>
        </Card>
        <Card className="border-hold/40">
          <CardHeader><CardDescription className="flex items-center gap-2"><CalendarClock className="size-4" /> FCC SIM-change rules</CardDescription>
            <CardTitle className="text-4xl text-hold tabular">{days > 0 ? `${days} days` : "In force"}</CardTitle></CardHeader>
          <CardContent className="text-sm text-muted-foreground">Mandatory for wireless carriers from December 17, 2026 (47 CFR 64.2010(h)(9)). Port-out rules follow on December 18.</CardContent>
        </Card>
      </div>

      <div className="grid gap-3">
        {hits.loading && <LoadingBlock rows={3} height="h-32" />}
        {hits.error && <ErrorState message={hits.error} onRetry={hits.retry} />}
        {hits.data?.items.length === 0 && <p className="text-muted-foreground">No paragraph matches. Try the words a rule would use, like "port-out" or "account lock".</p>}
        {hits.data?.items.map((h: RegHit, i: number) => (
          <Card key={h.citation + (h.version ?? "")} className={i === 0 ? "ring-1 ring-ring/30" : ""}>
            <CardHeader className="flex flex-row items-start justify-between gap-3">
              <div>
                <CardTitle className="text-base"><a href={h.source} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 hover:underline">{h.citation}<ExternalLink className="size-3.5 text-muted-foreground" /></a></CardTitle>
                <CardDescription>{h.heading}</CardDescription>
              </div>
              {h.status === "current" ? <Badge variant="outline" className="border-allow/40 text-allow">In force</Badge>
                : <Badge variant="outline" className="border-hold/40 text-hold">Superseded{h.version ? ` · ${h.version}` : ""}</Badge>}
            </CardHeader>
            <CardContent><Highlighted text={h.text} quote={h.quote} /></CardContent>
          </Card>
        ))}
      </div>

      <section className="mt-10">
        <h2 className="mb-1 flex items-center gap-2 text-xl font-semibold"><FileClock className="size-5" /> What changed in the rule text on November 18, 2026</h2>
        <p className="mb-4 max-w-3xl text-muted-foreground">In the 2025 text these paragraphs read "[Reserved]". A system that indexed the old text would say no lock or notification is required.</p>
        {changed.loading && <LoadingBlock rows={2} />}
        {changed.error && <ErrorState message={changed.error} onRetry={changed.retry} />}
        <div className="grid gap-3">
          {(all ? ch : ch.slice(0, 3)).map((c) => (
            <Card key={c.citation}>
              <CardContent className="grid gap-4 md:grid-cols-2">
                <div><Badge variant="outline" className="mb-2 border-hold/40 text-hold">2025 text</Badge>
                  <p className="font-serif text-[15px] text-muted-foreground">{c.before ?? "Not in the 2025 text: covered by the reserved range."}</p></div>
                <div><Badge variant="outline" className="mb-2 border-allow/40 text-allow">{c.citation} · in force</Badge>
                  <p className="font-serif text-[15px] leading-relaxed">{(c.now ?? "").slice(0, 460)}{(c.now ?? "").length > 460 ? "…" : ""}</p></div>
              </CardContent>
            </Card>
          ))}
        </div>
        {ch.length > 3 && <Button variant="outline" className="mt-3" onClick={() => setAll((v) => !v)}>{all ? "Show fewer" : `Show all ${ch.length} changed paragraphs`}</Button>}
      </section>

      {r && (
        <section className="mt-10">
          <h2 className="mb-1 text-xl font-semibold">The record 47 CFR 64.2010(h)(8) requires</h2>
          <p className="mb-4 max-w-3xl text-muted-foreground">Computed from ShipGate's decisions over the test accounts. What a case system would hold (time to remediate, complaints) is marked as not available rather than made up.</p>
          <Card><CardContent className="grid gap-x-8 sm:grid-cols-2">
            {[["SIM change requests", r.total_requests], ["Went through", r.successful], ["Held or escalated", r.held_or_escalated],
              ["Fraudulent and went through", r.successful_fraudulent], ["Fraudulent and stopped", r.fraudulent_stopped],
              ["Used knowledge questions", r.requests_using_knowledge_questions], ["Average time to fix a fraudulent change", "not available"],
              ["Complaints about fraudulent changes", "not available"], ["Retention", r.retention]].map(([k, v]) => (
              <div key={String(k)} className="flex justify-between gap-4 border-b py-2 text-sm"><span className="text-muted-foreground">{k}</span>
                <span className="tabular">{typeof v === "number" ? v.toLocaleString() : String(v)}</span></div>))}
          </CardContent></Card>
        </section>
      )}
    </>
  );
}
