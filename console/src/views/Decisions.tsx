import { useMemo, useState } from "react";
import { Ban, Check, Link2, RefreshCw, ScrollText, ShieldAlert, ShieldCheck } from "lucide-react";
import { api } from "@/api";
import type { DecisionRecord } from "@/types";
import { useApi } from "@/lib/useApi";
import { RULE_SHORT } from "@/lib/words";
import { PageHeader, Stat } from "@/components/PageHeader";
import { ErrorState, LoadingBlock } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";

const WHAT: Record<string, { label: string; cls: string; icon: typeof Check }> = {
  approve_hold: { label: "Held", cls: "border-transparent bg-hold text-primary-foreground", icon: Check },
  reject_hold: { label: "Released", cls: "border-allow/40 bg-allow/15 text-allow", icon: Check },
  decline_hold: { label: "Hold declined", cls: "border-border text-muted-foreground", icon: Ban },
};

const when = (iso: string | null) => {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(+d) ? "" : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
};

export function Decisions() {
  const d = useApi(() => api.decisions());
  const [only, setOnly] = useState("all");
  const items = useMemo(() => (d.data?.items ?? []).filter((i) =>
    only === "all" || (only === "held" ? i.action === "approve_hold" : only === "released" ? i.action === "reject_hold" : i.action === "decline_hold")), [d.data, only]);

  return (
    <>
      <PageHeader title="Decisions you made"
        actions={<Button variant="outline" size="sm" onClick={d.retry}><RefreshCw /> Refresh</Button>}>
        Every hold a person approved, released or declined, from the review queue and the investigator. Each entry is
        chained to the one before it, so changing any old entry would break the check below.
      </PageHeader>

      {d.loading && <LoadingBlock rows={3} height="h-24" />}
      {d.error && <ErrorState message={d.error} onRetry={d.retry} />}
      {d.data && (
        <div className="grid gap-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Holds approved" value={d.data.counts.held} tone="hold" />
            <Stat label="Released" value={d.data.counts.released} tone="allow" />
            <Stat label="Holds declined" value={d.data.counts.declined} />
            <Card className="gap-2 py-4">
              <CardContent className="flex items-start gap-3">
                {d.data.chain_intact ? <ShieldCheck className="mt-0.5 size-5 text-allow" /> : <ShieldAlert className="mt-0.5 size-5 text-destructive" />}
                <div>
                  <div className="text-sm font-medium">{d.data.chain_intact ? "Tamper check passed" : "Tamper check FAILED"}</div>
                  <div className="text-xs text-muted-foreground">{d.data.records_checked} entr{d.data.records_checked === 1 ? "y" : "ies"} checked, each linked to the last</div>
                </div>
              </CardContent>
            </Card>
          </div>

          {d.data.storage === "temporary" && (
            <Alert>
              <ScrollText />
              <AlertTitle>This demo keeps the log in temporary storage</AlertTitle>
              <AlertDescription>The free hosting plan has no permanent disk, so the log starts empty again after the site sleeps or restarts. On your own computer it is kept in a file.</AlertDescription>
            </Alert>
          )}

          <Card>
            <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle className="text-base">The log</CardTitle>
                <CardDescription>Newest first</CardDescription>
              </div>
              <Tabs value={only} onValueChange={(v) => setOnly(String(v))}>
                <TabsList><TabsTrigger value="all">All</TabsTrigger><TabsTrigger value="held">Held</TabsTrigger><TabsTrigger value="released">Released</TabsTrigger><TabsTrigger value="declined">Declined</TabsTrigger></TabsList>
              </Tabs>
            </CardHeader>
            <CardContent>
              {items.length === 0 ? (
                <Empty>
                  <EmptyHeader>
                    <EmptyMedia variant="icon"><ScrollText /></EmptyMedia>
                    <EmptyTitle>{d.data.items.length ? "None of this kind yet" : "No decisions yet"}</EmptyTitle>
                    <EmptyDescription>Open the <a className="underline" href="#review">Review queue</a>, pick an action and press Approve hold or Release, or run the <a className="underline" href="#investigate">Investigator</a> and answer its hold request. It appears here straight away.</EmptyDescription>
                  </EmptyHeader>
                </Empty>
              ) : (
                <ol className="grid gap-2">{items.map((i) => <Row key={i.seq} r={i} />)}</ol>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </>
  );
}

function Row({ r }: { r: DecisionRecord }) {
  const w = WHAT[r.action] ?? { label: r.action, cls: "", icon: Check };
  const rules = (r.agent_rules ?? []).map((x) => RULE_SHORT[x] ?? x);
  return (
    <li className="grid gap-2 rounded-lg border p-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-start">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <Badge className={w.cls} variant="outline"><w.icon /> {w.label}</Badge>
          <a href="#review" className="font-medium hover:underline">Session #{r.session_id}</a>
          <span className="text-sm text-muted-foreground">by {r.reviewer || "unnamed"} · {r.source === "investigator" ? "via the investigator" : "from the review queue"}</span>
        </div>
        {r.reason && <p className="mt-1.5 text-sm">“{r.reason}”</p>}
        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {r.agent_decision && <span>Agent said: {r.agent_decision === "HOLD" ? "hold" : r.agent_decision === "ABSTAIN" ? "escalate" : "release"}{rules.length ? ` (${rules.join(", ")})` : ""}</span>}
          {r.cited && <span>Section relied on: <span className="text-foreground">{r.cited}</span></span>}
        </div>
      </div>
      <div className="text-xs text-muted-foreground sm:text-right">
        <div>{when(r.at)}</div>
        <div className="mt-1 flex items-center gap-1 font-mono sm:justify-end" title={`This entry: ${r.digest}\nPrevious: ${r.prev}`}>
          <Link2 className="size-3" /> #{r.seq} · {r.digest.slice(0, 10)}…
        </div>
      </div>
    </li>
  );
}
