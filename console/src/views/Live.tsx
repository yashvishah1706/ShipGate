import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";
import { real } from "@/api";
import type { ReplayItem } from "@/types";
import { FlowCanvas } from "@/components/FlowCanvas";
import { CaseSheet } from "@/components/CaseSheet";
import { PageHeader, Stat } from "@/components/PageHeader";
import { DecisionBadge } from "@/components/DecisionBadge";
import { ErrorState } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ACTION_WORDS, KIND_WORDS, RULE_SHORT, RULE_WORDS, usd } from "@/lib/words";

type Filter = "all" | "held" | "attacks";

export function Live() {
  const buf = useRef<ReplayItem[]>([]);
  const offset = useRef(3000);       // skip the store's first weeks, when every order is a first order
  const loading = useRef(false);
  const [paused, setPaused] = useState(false);
  const [speed, setSpeed] = useState("1");
  const [recent, setRecent] = useState<ReplayItem[]>([]);
  const [pick, setPick] = useState<ReplayItem | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [err, setErr] = useState<string | null>(null);
  const [c, setC] = useState({ seen: 0, held: 0, real: 0, realHeld: 0, atk: 0, atkHeld: 0 });

  const refill = useCallback(() => {
    if (loading.current) return;
    loading.current = true;
    real.replay(offset.current, 400).then((r) => {
      setErr(null);
      offset.current = (offset.current + r.items.length) % Math.max(r.total, 1);
      buf.current.push(...r.items);
    }).catch((e: Error) => setErr(e.message)).finally(() => { loading.current = false; });
  }, []);
  useEffect(refill, [refill]);
  const feed = useCallback(() => { if (buf.current.length < 150) refill(); return buf.current.shift() ?? null; }, [refill]);
  const onExit = useCallback((i: ReplayItem) => {
    const r = i.kind === "real", h = i.decision === "HOLD";
    setC((c) => ({ seen: c.seen + 1, held: c.held + +h, real: c.real + +r, realHeld: c.realHeld + +(r && h),
                   atk: c.atk + +!r, atkHeld: c.atkHeld + +(!r && h) }));
    setRecent((x) => [i, ...x].slice(0, 80));
  }, []);
  const onPick = useCallback((i: ReplayItem) => setPick(i), []);
  const rows = useMemo(() => recent.filter((r) =>
    filter === "all" ? true : filter === "held" ? r.decision !== "ALLOW" : r.kind !== "real").slice(0, 25), [recent, filter]);
  const p = (a: number, b: number) => (b ? `${((100 * a) / b).toFixed(1)}%` : "—");

  return (
    <>
      <PageHeader title="Every phone order and SIM change, checked before it happens"
        actions={<>
          <ToggleGroup value={[speed]} onValueChange={(v) => v[0] && setSpeed(v[0])} variant="outline" size="sm" aria-label="Replay speed">
            <ToggleGroupItem value="0.5">0.5×</ToggleGroupItem>
            <ToggleGroupItem value="1">1×</ToggleGroupItem>
            <ToggleGroupItem value="3">3×</ToggleGroupItem>
          </ToggleGroup>
          <Button variant="outline" size="sm" onClick={() => setPaused((x) => !x)}>
            {paused ? <><Play /> Resume</> : <><Pause /> Pause</>}
          </Button>
        </>}>
        Real orders from a UK online store with 800 fraud attacks mixed in, replayed exactly as ShipGate decided them.
        Click any dot or row to see why.
      </PageHeader>
      {err && <div className="mb-4"><ErrorState message={`The replay could not load: ${err}`} onRetry={refill} /></div>}
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Actions checked" value={c.seen.toLocaleString()} hint="since you opened this page" />
        <Stat label="Held for review" value={c.held.toLocaleString()} tone="hold" hint={`${p(c.held, c.seen)} of everything`} />
        <Stat label="Attacks held" value={p(c.atkHeld, c.atk)} tone="allow" hint={`${c.atkHeld} of ${c.atk} attack actions`} />
        <Stat label="Honest orders held" value={p(c.realHeld, c.real)} hint={`${c.realHeld} of ${c.real}. The full run: 5.07%`} />
      </div>
      <Card className="mb-6">
        <CardHeader>
          <CardTitle>The checks, in order</CardTitle>
          <CardDescription>Each dot is one action moving through ShipGate. It turns amber if held, green if released.</CardDescription>
        </CardHeader>
        <CardContent><FlowCanvas feed={feed} paused={paused} speed={Number(speed)} onExit={onExit} onPick={onPick} /></CardContent>
      </Card>
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-4">
          <div><CardTitle>Latest decisions</CardTitle><CardDescription>Newest first. Select a row for the full reasoning.</CardDescription></div>
          <Tabs value={filter} onValueChange={(v) => setFilter(v as Filter)}>
            <TabsList><TabsTrigger value="all">All</TabsTrigger><TabsTrigger value="held">Held</TabsTrigger><TabsTrigger value="attacks">Attacks</TabsTrigger></TabsList>
          </Tabs>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader><TableRow><TableHead>Action</TableHead><TableHead>Source</TableHead><TableHead className="text-right">Value</TableHead><TableHead>Decision</TableHead><TableHead>Reason</TableHead></TableRow></TableHeader>
            <TableBody>
              {rows.length === 0 && <TableRow><TableCell colSpan={5} className="py-10 text-center text-muted-foreground">Decisions appear here as they leave the checks.</TableCell></TableRow>}
              {rows.map((r) => (
                <TableRow key={r.key} className="cursor-pointer" tabIndex={0} onClick={() => setPick(r)} onKeyDown={(e) => e.key === "Enter" && setPick(r)}>
                  <TableCell className="font-medium">{ACTION_WORDS[r.action_type] ?? r.action_type}</TableCell>
                  <TableCell>{r.kind === "real" ? <span className="text-muted-foreground">Real order</span>
                    : <Badge variant="secondary">{(KIND_WORDS[r.kind] ?? r.kind).replace("Attack: ", "Attack · ")}</Badge>}</TableCell>
                  <TableCell className="text-right tabular">{usd(r.value_usd)}</TableCell>
                  <TableCell><DecisionBadge d={r.decision} /></TableCell>
                  <TableCell className="space-x-1">{r.fired.map((f) => <Badge key={f} variant="outline" title={RULE_WORDS[f]}>{RULE_SHORT[f] ?? f}</Badge>)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="mt-4 text-xs text-muted-foreground">Recorded when the real orders were streamed through Kafka, Redis and the decision agent.
            The order history is real; delivery addresses and the attacks were added, because the store's data has neither.</p>
        </CardContent>
      </Card>
      <CaseSheet item={pick} onClose={() => setPick(null)} />
    </>
  );
}
