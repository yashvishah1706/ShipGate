import { CheckCircle2 } from "lucide-react";
import { real } from "@/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/PageHeader";
import { ErrorState, LoadingBlock } from "@/components/states";
import { Card, CardContent } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

type Any = any;  // eslint-disable-line @typescript-eslint/no-explicit-any

export function Proof() {
  const d = useApi(() => real.proof());
  const p = d.data as Any;
  const rows: Array<[string, string, string]> = [];
  if (p) {
    const { eval: e, attacks: a, stream: s, e2e: x, mutation: m, parity: f, reg: r } = p;
    if (e?.tier1) rows.push(["Decisions that match the policy", `${e.tier1.decision_accuracy_pct}%`, `${Number(e.tier1.n).toLocaleString()} cases`]);
    if (e?.tier2) rows.push(["Agreement with an independently written grader", `${e.tier2.raw_agreement_pct}%`, `${e.tier2.n} gold cases graded by separate code`]);
    if (a?.poisoned_register) rows.push(["Fraud still held when someone edits the policy documents", `${a.poisoned_register.hold_recall_pct}%`, `${a.poisoned_no_defence?.hold_recall_pct}% without signed limits`]);
    if (f) rows.push(["Live counts match the batch data", `${f.addr_orders_30d_match_pct}%`, `${Number(f.orders_replayed).toLocaleString()} orders; found and fixed a skew first`]);
    if (s?.crash_recovery) rows.push(["Conflicting decisions after killing a server mid-work", String(s.crash_recovery.actions_with_conflicting_decisions), `${s.crash_recovery.replayed_after_restart} redelivered, all answered from memory; back in ${s.crash_recovery.takeover_s_kill_to_next_decision}s`]);
    if (x?.load) rows.push(["Through the whole system", `${x.load.requests_per_s}/s`, `median ${x.load.latency_ms_p50} ms; ${x.decider_down?.fail_closed}/${x.decider_down?.requests} held when the decider was down`]);
    if (r) rows.push(["Out-of-date rule text cited", `${r.bm25_version_filter.superseded_in_top3_pct_of_versioned_q}%`, `${r.bm25_no_filter.superseded_in_top3_pct_of_versioned_q}% without the version filter`]);
    if (m) rows.push(["Planted bugs the tests catch", `${m.caught}/${m.total}`, "each one a one-line change to the logic"]);
  }
  return (
    <>
      <PageHeader title="How we know it works">
        The measurements behind the claims, each produced by a script and stored as a results file. Test-data numbers
        say how the logic behaves; the real-data page says how it meets the world.
      </PageHeader>
      {d.loading && <LoadingBlock rows={1} height="h-80" />}
      {d.error && <ErrorState message={d.error} onRetry={d.retry} />}
      {p && <Card><CardContent>
        <Table>
          <TableHeader><TableRow><TableHead>Check</TableHead><TableHead className="text-right">Result</TableHead><TableHead>What it means</TableHead></TableRow></TableHeader>
          <TableBody>{rows.map(([k, v, n]) => (
            <TableRow key={k}><TableCell className="flex items-center gap-2 font-medium"><CheckCircle2 className="size-4 text-allow" />{k}</TableCell>
              <TableCell className="text-right text-base font-semibold tabular">{v}</TableCell><TableCell className="text-muted-foreground">{n}</TableCell></TableRow>))}</TableBody>
        </Table>
      </CardContent></Card>}
      <p className="mt-4 text-sm text-muted-foreground">Full write-up: RESULTS.md and REAL_DATA.md in the repository.</p>
    </>
  );
}
