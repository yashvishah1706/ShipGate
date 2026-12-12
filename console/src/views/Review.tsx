import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Check, ClipboardCheck, Search, ShieldOff } from "lucide-react";
import { api } from "@/api";
import type { QueueItem, SessionResult } from "@/types";
import { useApi } from "@/lib/useApi";
import { evidenceRows, reviewError, words } from "@/format";
import { ACTION_WORDS, RULE_WORDS, usd } from "@/lib/words";
import { PageHeader } from "@/components/PageHeader";
import { DecisionBadge } from "@/components/DecisionBadge";
import { LawPanel } from "@/components/LawPanel";
import { ErrorState, LoadingBlock } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { cn } from "@/lib/utils";

export function Review() {
  const q = useApi(() => api.queue(80));
  const [sel, setSel] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [only, setOnly] = useState("todo");
  const status = (i: QueueItem) => i.review?.action === "approve_hold" ? "held" : i.review?.action === "reject_hold" ? "released" : i.review ? "declined" : "todo";
  const n = (k: string) => (q.data?.items ?? []).filter((i) => status(i) === k).length;
  const items = useMemo(() => (q.data?.items ?? []).filter((i) =>
    (only === "all" || status(i) === only) &&
    (!text || `${i.session_id} ${i.action_type} ${i.channel}`.toLowerCase().includes(text.toLowerCase()))), [q.data, text, only]);

  return (
    <>
      <PageHeader title="Review queue">
        Run the decision agent on any queued action, read the evidence and the law behind it, then approve the hold
        or release it. Every outcome is written to a tamper-evident log.
      </PageHeader>
      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        <Card className="h-fit lg:sticky lg:top-20">
          <CardHeader className="gap-3">
            <div className="relative">
              <Search className="absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
              <Input className="pl-8" placeholder="Search session, action, channel" value={text} onChange={(e) => setText(e.target.value)} />
            </div>
            <Tabs value={only} onValueChange={(v) => setOnly(String(v))}>
              <TabsList className="w-full"><TabsTrigger value="todo">To review {q.data ? n("todo") : ""}</TabsTrigger><TabsTrigger value="held">You held {q.data ? n("held") : ""}</TabsTrigger><TabsTrigger value="released">You released {q.data ? n("released") : ""}</TabsTrigger><TabsTrigger value="all">All</TabsTrigger></TabsList>
            </Tabs>
          </CardHeader>
          <CardContent className="px-2">
            {q.loading && <div className="px-2"><LoadingBlock rows={6} height="h-12" /></div>}
            {q.error && <div className="px-2"><ErrorState message={q.error} onRetry={q.retry} /></div>}
            <ScrollArea className="h-[60vh]">
              {items.map((i) => (
                <button key={i.session_id} onClick={() => setSel(i.session_id)}
                  className={cn("flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-colors hover:bg-accent",
                    sel === i.session_id && "bg-accent ring-1 ring-ring/40")}>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium">{ACTION_WORDS[i.action_type] ?? words(i.action_type)}{i.order_value_usd ? ` · ${usd(i.order_value_usd)}` : ""}</div>
                    <div className="truncate text-xs text-muted-foreground">#{i.session_id} · day {i.day} · {words(i.channel)}{i.has_transcript ? " · call transcript" : ""}</div>
                  </div>
                  {i.review?.action === "approve_hold" ? <Badge className="border-transparent bg-hold text-primary-foreground"><Check /> Held{i.review.reviewer ? ` · ${i.review.reviewer}` : ""}</Badge>
                    : i.review?.action === "reject_hold" ? <Badge className="border-allow/40 bg-allow/15 text-allow" variant="outline">Released{i.review.reviewer ? ` · ${i.review.reviewer}` : ""}</Badge>
                    : <Badge variant="outline" className="text-muted-foreground">Agent: {i.expected === "HOLD" ? "hold" : i.expected === "ABSTAIN" ? "escalate" : "release"}</Badge>}
                </button>
              ))}
              {q.data && items.length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">{only === "held" ? "You haven't approved any holds yet. Pick an action under To review and press Approve hold." : only === "released" ? "You haven't released anything yet." : only === "todo" ? "Nothing left to review." : "Nothing matches."}</p>}
            </ScrollArea>
          </CardContent>
        </Card>
        {sel === null
          ? <Card><CardContent><Empty><EmptyHeader><EmptyMedia variant="icon"><ClipboardCheck /></EmptyMedia>
              <EmptyTitle>Pick an action from the queue</EmptyTitle>
              <EmptyDescription>The agent runs live on it: evidence, the company policy it cites, the federal rule behind it, and a grounding check.</EmptyDescription>
            </EmptyHeader></Empty></CardContent></Card>
          : <Detail id={sel} onDecided={() => q.retry()} />}
      </div>
    </>
  );
}

function Detail({ id, onDecided }: { id: number; onDecided: () => void }) {
  const s = useApi(() => api.session(id), [id]);
  if (s.loading) return <div className="grid gap-4"><LoadingBlock rows={1} height="h-32" /><LoadingBlock rows={1} height="h-72" /></div>;
  if (s.error || !s.data) return <ErrorState message={s.error ?? "No result"} onRetry={s.retry} />;
  return <DetailBody d={s.data} onDecided={onDecided} />;
}

function DetailBody({ d, onDecided }: { d: SessionResult; onDecided: () => void }) {
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader>
          <CardDescription>Session #{d.session_id}</CardDescription>
          <CardTitle className="flex flex-wrap items-center gap-3 text-xl">
            <DecisionBadge d={d.decision} long className="text-sm" />
            {d.grounded ? <Badge variant="outline" className="border-allow/40 text-allow"><Check /> Every citation checked</Badge>
              : <Badge variant="destructive">Not grounded: {d.unsupported.join(", ")}</Badge>}
            {d.stale_citation && <Badge variant="destructive">Stale section in top 3</Badge>}
          </CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3">
          <p className="text-[15px] leading-relaxed">{d.finding}</p>
          {d.fired.length > 0 && <div className="grid gap-2">{d.fired.map((r) => (
            <div key={r} className="flex items-start gap-3 rounded-lg border p-3 text-sm">
              <Badge variant="outline" className="font-mono">{r}</Badge><span>{RULE_WORDS[r]}</span></div>))}</div>}
        </CardContent>
      </Card>
      <Card>
        <CardContent>
          <Tabs defaultValue="law">
            <TabsList><TabsTrigger value="law">The law</TabsTrigger><TabsTrigger value="evidence">Evidence</TabsTrigger>
              <TabsTrigger value="policy">Policy cited</TabsTrigger>{d.transcript && <TabsTrigger value="call">Call transcript</TabsTrigger>}</TabsList>
            <TabsContent value="law" className="pt-4">{d.regulatory_basis ? <LawPanel basis={d.regulatory_basis} /> : null}</TabsContent>
            <TabsContent value="evidence" className="pt-4">
              <dl className="grid gap-x-6 sm:grid-cols-2">
                {evidenceRows(d.evidence, d.recovered_markers).map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-4 border-b py-2 text-sm"><dt className="text-muted-foreground">{k}</dt><dd className="text-right tabular">{v}</dd></div>
                ))}
              </dl>
              <p className="mt-3 text-xs text-muted-foreground">Limits come from the {d.threshold_source ?? "unknown"} source{d.untrusted_in_top3 ? "; an unvouched section reached the top 3 and was ignored" : ""}.</p>
            </TabsContent>
            <TabsContent value="policy" className="grid gap-3 pt-4">
              {d.citations.map((c) => (
                <div key={c.chunk_id} className="rounded-lg border p-3">
                  <div className="mb-1 flex items-center justify-between text-xs text-muted-foreground"><span>{c.doc_id} · {c.citation}</span><Badge variant="outline">{c.status}</Badge></div>
                  <p className="text-sm leading-relaxed">{c.text.length > 520 ? c.text.slice(0, 520) + "…" : c.text}</p>
                </div>))}
            </TabsContent>
            {d.transcript && <TabsContent value="call" className="pt-4"><pre className="max-h-80 overflow-auto rounded-lg bg-muted p-4 font-sans text-sm whitespace-pre-wrap">{d.transcript}</pre></TabsContent>}
          </Tabs>
        </CardContent>
      </Card>
      <ReviewForm id={d.session_id} cited={d.citations} onDecided={onDecided} />
    </div>
  );
}

function ReviewForm({ id, cited, onDecided }: { id: number; cited: SessionResult["citations"]; onDecided: () => void }) {
  // The policy sections the agent quoted for this action: releasing means saying
  // which of them you relied on, so offer exactly those instead of a blank box.
  const sections = useMemo(() => {
    const seen = new Map<string, string>();
    for (const c of cited ?? []) if (c.doc_id && !seen.has(c.doc_id)) seen.set(c.doc_id, c.citation || c.doc_id);
    return [...seen.entries()];
  }, [cited]);
  const [who, setWho] = useState(() => { try { return localStorage.getItem("sg-reviewer") ?? ""; } catch { return ""; } });
  const [why, setWhy] = useState(""), [doc, setDoc] = useState(sections[0]?.[0] ?? "");
  const [busy, setBusy] = useState(false);
  const go = async (action: "approve_hold" | "reject_hold") => {
    const e = reviewError(action, why, doc);
    if (e) { toast.error(e); return; }
    setBusy(true);
    try {
      try { localStorage.setItem("sg-reviewer", who); } catch { /* storage blocked */ }
      const r = await api.review(id, { reviewer: who || "unnamed", action, reason: why, cited_doc_id: action === "reject_hold" ? doc || null : null });
      toast.success(action === "approve_hold" ? "Hold approved and recorded" : "Released and recorded", {
        description: `Log entry ${r.seq} · ${r.digest.slice(0, 12)}…`,
        action: { label: "See all decisions", onClick: () => { window.location.hash = "decisions"; } } });
      setWhy(""); onDecided();
    } catch (err) { toast.error((err as Error).message); }
    setBusy(false);
  };
  return (
    <Card>
      <CardHeader><CardTitle>Your decision</CardTitle><CardDescription>Both outcomes go into the hash-chained log. A release must name the section you relied on.</CardDescription></CardHeader>
      <CardContent>
        <FieldGroup className="grid gap-4 md:grid-cols-3">
          <Field><FieldLabel htmlFor="who">Reviewer</FieldLabel><Input id="who" value={who} onChange={(e) => setWho(e.target.value)} placeholder="Your name" /></Field>
          <Field><FieldLabel htmlFor="why">Reason</FieldLabel><Input id="why" value={why} onChange={(e) => setWhy(e.target.value)} placeholder="Required" /></Field>
          <Field><FieldLabel htmlFor="doc">Section relied on</FieldLabel>
            {sections.length ? (
              <select id="doc" value={doc} onChange={(e) => setDoc(e.target.value)}
                className="h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 dark:bg-input/30">
                {sections.map(([id, label]) => <option key={id} value={id} className="bg-popover">{label === id ? id : `${id} · ${label}`}</option>)}
              </select>
            ) : <Input id="doc" value={doc} onChange={(e) => setDoc(e.target.value)} placeholder="e.g. POL-ORD-v3" />}
            <FieldDescription>Only needed to release: which policy section makes it safe</FieldDescription></Field>
        </FieldGroup>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button disabled={busy} onClick={() => void go("approve_hold")}><Check /> Approve hold</Button>
          <Button disabled={busy} variant="outline" onClick={() => void go("reject_hold")}><ShieldOff /> Release</Button>
        </div>
      </CardContent>
    </Card>
  );
}
