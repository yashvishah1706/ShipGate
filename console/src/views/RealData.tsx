import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, XAxis, YAxis } from "recharts";
import { ExternalLink } from "lucide-react";
import { real } from "@/api";
import { useApi } from "@/lib/useApi";
import { KIND_WORDS, pct, usd } from "@/lib/words";
import { PageHeader, Stat } from "@/components/PageHeader";
import { StateMap } from "@/components/StateMap";
import { ErrorState, LoadingBlock } from "@/components/states";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";

type Any = any;  // eslint-disable-line @typescript-eslint/no-explicit-any

// Chart keys must be valid CSS identifiers: the container turns them into --color-<key>.
const KEY: Record<string, string> = { "Number portability": "porting", Cramming: "cramming", Privacy: "privacy", Slamming: "slamming" };
const ISSUES = ["porting", "cramming", "privacy", "slamming"] as const;
const complaintsCfg = {
  porting: { label: "Number portability", color: "var(--chart-1)" },
  cramming: { label: "Cramming", color: "var(--chart-4)" },
  privacy: { label: "Privacy", color: "var(--chart-3)" },
  slamming: { label: "Slamming", color: "var(--chart-5)" },
} satisfies ChartConfig;
const rekey = (v: Record<string, number>) => Object.fromEntries(Object.entries(v).map(([k, n]) => [KEY[k] ?? k, n]));

function Source({ href, children }: { href?: string; children: React.ReactNode }) {
  return <CardFooter className="text-xs text-muted-foreground">{href
    ? <a href={href} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:text-foreground">{children}<ExternalLink className="size-3" /></a> : children}</CardFooter>;
}

function Complaints({ c }: { c: Any }) {
  const [issue, setIssue] = useState<string>("Number portability");
  const years = useMemo(() => Object.entries(c.yearly as Record<string, Record<string, number>>)
    .filter(([y]) => Number(y) >= 2015).map(([y, v]) => ({ year: y, ...rekey(v) })), [c]);
  const monthly = useMemo(() => Object.entries(c.monthly_since_2024 as Record<string, Record<string, number>>)
    .map(([m, v]) => ({ month: m, ...rekey(v) })), [c]);
  const np = c.number_portability_2026_vs_2025;
  return (
    <div className="grid gap-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Real FCC phone complaints" value={c.rows.toLocaleString()} hint={`${c.first.slice(0, 4)} to ${c.last}`} />
        <Stat label="Number-portability, 2026 so far" value={np["2026_to_date"].toLocaleString()} tone="hold" hint={`through ${np["2026_to_date_through"]}`} />
        <Stat label="Number-portability, all of 2025" value={np["2025"].toLocaleString()} />
        <Stat label="Filed about wireless service" value={`${c.wireless_share_pct}%`} />
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Complaints per year</CardTitle><CardDescription>{c.last.slice(0, 4)} is a partial year, through {c.last}.</CardDescription></CardHeader>
          <CardContent>
            <ChartContainer config={complaintsCfg} className="aspect-auto h-72 w-full">
              <LineChart data={years} margin={{ left: 4, right: 12 }}>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="year" tickLine={false} axisLine={false} tickMargin={8} />
                <YAxis tickLine={false} axisLine={false} width={48} tickFormatter={(v) => `${v / 1000}k`} />
                <ChartTooltip content={<ChartTooltipContent />} />
                <ChartLegend content={<ChartLegendContent />} />
                {ISSUES.map((k) => <Line key={k} dataKey={k} type="monotone" stroke={`var(--color-${k})`} strokeWidth={k === "porting" ? 3 : 1.5} dot={false} />)}
              </LineChart>
            </ChartContainer>
          </CardContent>
          <Source href={c.source}>FCC Consumer Complaints Data (opendata.fcc.gov). Complaints are not confirmed fraud.</Source>
        </Card>
        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-3">
            <div><CardTitle>Per resident, by state</CardTitle><CardDescription>Wireless complaints since January 2025, per 100,000 people</CardDescription></div>
            <ToggleGroup value={[issue]} onValueChange={(v) => v[0] && setIssue(v[0])} variant="outline" size="sm">
              <ToggleGroupItem value="Number portability">Porting</ToggleGroupItem>
              <ToggleGroupItem value="Privacy">Privacy</ToggleGroupItem>
              <ToggleGroupItem value="Cramming">Cramming</ToggleGroupItem>
            </ToggleGroup>
          </CardHeader>
          <CardContent><StateMap counts={c.states_wireless_since_2025} issue={issue} /></CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader><CardTitle>Month by month since 2024</CardTitle><CardDescription>Number-portability complaints against the other three issues</CardDescription></CardHeader>
        <CardContent>
          <ChartContainer config={complaintsCfg} className="aspect-auto h-60 w-full">
            <BarChart data={monthly}>
              <CartesianGrid vertical={false} />
              <XAxis dataKey="month" tickLine={false} axisLine={false} tickMargin={8} minTickGap={24} />
              <YAxis tickLine={false} axisLine={false} width={40} />
              <ChartTooltip content={<ChartTooltipContent />} />
              {ISSUES.map((k, i) => <Bar key={k} dataKey={k} stackId="a" fill={`var(--color-${k})`} radius={i === ISSUES.length - 1 ? [3, 3, 0, 0] : 0} />)}
            </BarChart>
          </ChartContainer>
        </CardContent>
      </Card>
    </div>
  );
}

function Payments({ p }: { p: Any }) {
  const sample = useApi(() => real.payrisk());
  const budgets = ["0.5", "1", "2", "5"].map((b) => ({ budget: `${b}%`, caught: p.model[`review_${b}pct`].fraud_recall_pct, precision: p.model[`review_${b}pct`].precision_pct }));
  const link = Object.entries(p.linkage_fraud_rate_by_component_size as Record<string, Any>).map(([k, v]) => ({ size: k, rate: v.fraud_rate_pct, n: v.transactions }));
  const ratio = (p.linkage_fraud_rate_by_component_size[">20"].fraud_rate_pct / p.linkage_fraud_rate_by_component_size["1"].fraud_rate_pct).toFixed(1);
  const rows = (sample.data?.items ?? []).filter((_, i, a) => i % Math.max(1, Math.floor(a.length / 12)) === 0).slice(0, 12);
  return (
    <div className="grid gap-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Real transactions" value={p.transactions.toLocaleString()} hint={`${p.fraud.toLocaleString()} confirmed fraud (${p.fraud_rate_pct}%)`} />
        <Stat label="Ranking quality on unseen weeks" value={p.model.roc_auc} tone="allow" hint={`amount and card type alone: ${p.baseline_amount_and_card_type.roc_auc}`} />
        <Stat label="Fraud caught reviewing 1%" value={pct(p.model.review_1pct.fraud_recall_pct)} hint={`${pct(p.model.review_1pct.precision_pct)} of reviews are real fraud`} />
        <Stat label="Fraud caught reviewing 5%" value={pct(p.model.review_5pct.fraud_recall_pct)} hint={`${pct(p.model.review_5pct.fraud_dollars_caught_pct)} of fraud dollars`} />
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>If analysts can review a fixed share of traffic</CardTitle><CardDescription>Trained on the first 75% of the timeline, tested on the last 25%</CardDescription></CardHeader>
          <CardContent>
            <ChartContainer config={{ caught: { label: "Fraud caught", color: "var(--chart-2)" }, precision: { label: "Reviews that are fraud", color: "var(--chart-1)" } }} className="aspect-auto h-64 w-full">
              <BarChart data={budgets}>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="budget" tickLine={false} axisLine={false} tickMargin={8} />
                <YAxis tickLine={false} axisLine={false} width={36} unit="%" />
                <ChartTooltip content={<ChartTooltipContent />} />
                <ChartLegend content={<ChartLegendContent />} />
                <Bar dataKey="caught" fill="var(--color-caught)" radius={4} isAnimationActive={false} />
                <Bar dataKey="precision" fill="var(--color-precision)" radius={4} isAnimationActive={false} />
              </BarChart>
            </ChartContainer>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Do linked groups carry more fraud?</CardTitle><CardDescription>Fraud rate by how many card holders share a device or email + zip</CardDescription></CardHeader>
          <CardContent className="grid gap-3">
            {link.map((l) => (
              <div key={l.size} className="grid grid-cols-[110px_1fr_60px] items-center gap-3 text-sm">
                <span className="text-muted-foreground">{l.size} holder{l.size === "1" ? "" : "s"}</span>
                <Progress value={(100 * l.rate) / 7} className={l.size === ">20" ? "[&>div]:bg-hold" : ""} />
                <span className="text-right tabular">{l.rate}%</span>
              </div>
            ))}
            <p className="mt-2 text-sm text-muted-foreground">Groups of more than 20 are {ratio}× as likely to be fraud. Adding group size to the model only moved it from {p.model_without_linkage.roc_auc} to {p.model.roc_auc}:
              linkage helps an analyst see a ring more than it helps the model rank one.</p>
          </CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader><CardTitle>Test-week transactions across the risk range</CardTitle>
          <CardDescription>Names like V258 and C13 are Vesta's anonymised fields, published without definitions.</CardDescription></CardHeader>
        <CardContent>
          {sample.loading && <LoadingBlock rows={1} height="h-40" />}
          {sample.data && !sample.data.available && <p className="text-sm text-muted-foreground">{sample.data.note}</p>}
          {rows.length > 0 && (
            <Table>
              <TableHeader><TableRow><TableHead>Transaction</TableHead><TableHead className="text-right">Amount</TableHead><TableHead>Card</TableHead><TableHead>Email</TableHead><TableHead className="w-40">Risk</TableHead><TableHead>Top reasons</TableHead><TableHead>Truth</TableHead></TableRow></TableHeader>
              <TableBody>{rows.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="tabular">{r.id}</TableCell><TableCell className="text-right tabular">{usd(r.amount_usd)}</TableCell>
                  <TableCell className="text-muted-foreground">{r.card_network} {r.card_type}</TableCell><TableCell className="text-muted-foreground">{r.email_domain}</TableCell>
                  <TableCell><div className="flex items-center gap-2"><div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full" style={{ width: `${r.score * 100}%`, background: r.score > 0.5 ? "var(--hold)" : "var(--muted-foreground)" }} /></div><span className="w-8 text-right text-xs tabular">{Math.round(r.score * 100)}</span></div></TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">{r.reasons.slice(0, 3).map((x) => x.feature).join(" ")}</TableCell>
                  <TableCell>{r.is_fraud ? <Badge className="bg-hold text-primary-foreground">fraud</Badge> : <Badge variant="outline">genuine</Badge>}</TableCell>
                </TableRow>))}</TableBody>
            </Table>
          )}
        </CardContent>
        <Source>IEEE-CIS Fraud Detection (Kaggle, Vesta). Used under the competition rules and not redistributed.</Source>
      </Card>
    </div>
  );
}

function Orders({ o }: { o: Any }) {
  const kinds = Object.entries(o.chains_caught_by_type as Record<string, string>).map(([k, v]) => {
    const [a, b] = v.split("/").map(Number);
    return { kind: (KIND_WORDS[k] ?? k).replace("Attack: ", ""), caught: a!, total: b!, pct: (100 * a!) / b! };
  }).sort((x, y) => y.pct - x.pct);
  return (
    <div className="grid gap-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Real orders streamed" value={o.real_orders.toLocaleString()} hint={`${o.named_customers.toLocaleString()} customers, ${o.real_period[0]} to ${o.real_period[1]}`} />
        <Stat label="Throughput" value={`${Math.round(o.throughput_per_s)}/s`} hint="Kafka → Redis → agent, two consumers" />
        <Stat label="Attacks held" value={pct(o.chain_recall_pct)} tone="allow" hint={`${o.attack_chains_injected} attack chains mixed in`} />
        <Stat label="Honest orders held" value={pct(o.real_false_hold_rate_pct, 2)} tone="hold" hint={`${o.real_orders_held.toLocaleString()} orders`} />
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Attacks caught, by kind</CardTitle></CardHeader>
          <CardContent className="grid gap-3">{kinds.map((k) => (
            <div key={k.kind} className="grid grid-cols-[170px_1fr_70px] items-center gap-3 text-sm">
              <span>{k.kind}</span><Progress value={k.pct} /><span className="text-right tabular">{k.caught}/{k.total}</span>
            </div>))}
            <p className="mt-2 text-sm text-muted-foreground">The weak spot matches the test data: callers who talk past an agent without leaving the usual traces.</p>
          </CardContent>
        </Card>
        <Card className="border-hold/40">
          <CardHeader><CardTitle>Why honest orders were held</CardTitle><CardDescription>The finding real data was needed for</CardDescription></CardHeader>
          <CardContent className="grid gap-3 text-sm leading-relaxed">
            <p>All {o.real_orders_held.toLocaleString()} came from one rule: an expensive order to an address added the same day.
              {" "}{Math.round((100 * o.real_holds_that_were_first_orders) / o.real_orders_held)}% were a customer's first order.</p>
            <p>This store sells wholesale, so first orders are large (median held order {usd(o.real_held_value_usd_median)}). The limit was set for
              phone orders and needs its own value for this kind of traffic. Test data could not have shown that.</p>
          </CardContent>
        </Card>
      </div>
      <Card><Source href="https://archive.ics.uci.edu/dataset/502/online+retail+ii">UCI Online Retail II (CC BY 4.0). The store's data has no fraud labels and no addresses: each customer ships to one home address, and the attacks were added.</Source></Card>
    </div>
  );
}

export function RealData() {
  const d = useApi(() => real.overview());
  const o = d.data as Any;
  return (
    <>
      <PageHeader title="Tested on real data">
        Three public datasets, each answering a question a fraud team asks before trusting a system like this. Every
        number comes from a script in the repository.
      </PageHeader>
      {d.loading && <LoadingBlock rows={3} height="h-40" />}
      {d.error && <ErrorState message={d.error} onRetry={d.retry} />}
      {o && (
        <Tabs defaultValue="complaints">
          <TabsList className="mb-4">
            <TabsTrigger value="complaints">Is it growing?</TabsTrigger>
            <TabsTrigger value="payments">Unseen card fraud</TabsTrigger>
            <TabsTrigger value="orders">Honest customers</TabsTrigger>
          </TabsList>
          <TabsContent value="complaints">{o.complaints ? <Complaints c={o.complaints} /> : <p className="text-muted-foreground">Complaint summary not built.</p>}</TabsContent>
          <TabsContent value="payments">{o.payrisk ? <Payments p={o.payrisk} /> : <p className="text-muted-foreground">Payment model results not built.</p>}</TabsContent>
          <TabsContent value="orders">{o.orders ? <Orders o={o.orders} /> : <p className="text-muted-foreground">Store-order run not built.</p>}</TabsContent>
        </Tabs>
      )}
    </>
  );
}
