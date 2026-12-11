import { real } from "@/api";
import type { ReplayItem } from "@/types";
import { ACTION_WORDS, KIND_WORDS, RULE_WORDS, usd } from "@/lib/words";
import { useApi } from "@/lib/useApi";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ScrollArea } from "@/components/ui/scroll-area";
import { DecisionBadge } from "@/components/DecisionBadge";
import { LawPanel } from "@/components/LawPanel";
import { ErrorState, LoadingBlock } from "@/components/states";

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return <div className="flex justify-between gap-4 border-b py-2 text-sm last:border-0"><span className="text-muted-foreground">{k}</span><span className="text-right tabular">{v}</span></div>;
}

export function CaseSheet({ item, onClose }: { item: ReplayItem | null; onClose: () => void }) {
  return (
    <Sheet open={!!item} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full sm:max-w-xl">
        {item && <CaseBody item={item} />}
      </SheetContent>
    </Sheet>
  );
}

function CaseBody({ item }: { item: ReplayItem }) {
  const c = useApi(() => real.replayCase(item.key), [item.key]);
  const f = item.online_features;
  return (
    <>
      <SheetHeader>
        <SheetDescription>{KIND_WORDS[item.kind] ?? item.kind}</SheetDescription>
        <SheetTitle className="text-2xl">{ACTION_WORDS[item.action_type] ?? item.action_type}{item.value_usd ? `, ${usd(item.value_usd)}` : ""}</SheetTitle>
        <div className="flex items-center gap-2 pt-1">
          <DecisionBadge d={item.decision} long />
          <span className="text-xs text-muted-foreground">decided in {item.agent_ms?.toFixed(1)} ms</span>
        </div>
      </SheetHeader>
      <Tabs defaultValue="why" className="flex-1 px-4 pb-4">
        <TabsList className="w-full">
          <TabsTrigger value="why">Why</TabsTrigger>
          <TabsTrigger value="knew">What it knew</TabsTrigger>
          <TabsTrigger value="law">The law</TabsTrigger>
        </TabsList>
        <ScrollArea className="h-[calc(100vh-220px)] pr-3">
          <TabsContent value="why" className="grid gap-3 pt-3">
            {item.fired.length === 0
              ? <p className="text-sm text-muted-foreground">No rule fired. Every check passed, so the action went ahead.</p>
              : item.fired.map((r) => (
                <div key={r} className="rounded-lg border p-3">
                  <div className="text-sm">{RULE_WORDS[r] ?? r}</div>
                  <div className="mt-1 font-mono text-xs text-muted-foreground">{r}</div>
                </div>
              ))}
            <p className="text-xs text-muted-foreground">Company policy sections cited: {item.citations.join(", ") || "none"}</p>
          </TabsContent>
          <TabsContent value="knew" className="pt-3">
            <Row k="Account" v={item.account_id} />
            <Row k="Day of the run" v={item.day} />
            {f && <>
              <Row k="Orders to this address, last 30 days" v={f.addr_orders_30d ?? 0} />
              <Row k="Different accounts using this address" v={f.addr_accounts_30d ?? 0} />
              <Row k="Accounts linked by card or device" v={f.linked_component_accounts ?? 0} />
            </>}
            <p className="mt-3 text-xs text-muted-foreground">Counts come live from Redis as orders stream in, not from a batch table.</p>
          </TabsContent>
          <TabsContent value="law" className="pt-3">
            {c.loading && <LoadingBlock rows={2} />}
            {c.error && <ErrorState message={c.error} onRetry={c.retry} />}
            {c.data && <LawPanel basis={c.data.regulatory_basis} />}
          </TabsContent>
        </ScrollArea>
      </Tabs>
    </>
  );
}
