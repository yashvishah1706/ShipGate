import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Bot, Check, CircleCheck, Hand, Play, X } from "lucide-react";
import { api } from "@/api";
import type { Investigation } from "@/types";
import { useApi } from "@/lib/useApi";
import { ACTION_WORDS } from "@/lib/words";
import { PageHeader } from "@/components/PageHeader";
import { ErrorState, LoadingBlock } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Spinner } from "@/components/ui/spinner";
import { Field, FieldLabel } from "@/components/ui/field";

const TOOL_WORDS: Record<string, string> = {
  get_account: "Looked up the account",
  get_recent_actions: "Listed recent SIM changes, transfers and orders",
  get_account_events: "Read the account's event history",
  get_address_activity: "Checked who else ships to the delivery address",
  get_linked_accounts: "Found accounts sharing a card or device",
  evaluate_action: "Ran ShipGate on one action",
  search_policy: "Looked up the governing policy section",
  place_hold: "Proposed a hold",
};

// Tool results arrive as (possibly truncated) JSON. Say what they mean in words.
function summarise(tool: string, raw: string): string {
  const grab = (k: string) => raw.match(new RegExp(`"${k}": ("[^"]*"|[\\w.]+)`))?.[1]?.replace(/"/g, "");
  const list = (k: string) => raw.match(new RegExp(`"${k}": \\[([^\\]]*)\\]`))?.[1]?.replace(/"/g, "").split(", ").filter(Boolean) ?? [];
  if (tool === "evaluate_action") {
    const d = grab("decision"), f = list("fired");
    return d === "HOLD" ? `Held${f.length ? `: ${f.join(", ")}` : ""}` : d === "ALLOW" ? "Released: no rule fired" : d ? `Escalated` : raw.slice(0, 120);
  }
  if (tool === "get_account") return `Customer for ${grab("tenure_days")} days · account lock ${grab("lock_enabled") === "true" ? "on" : "off"} · identity in a known breach: ${grab("identity_in_exposed_set") === "true" ? "yes" : "no"}`;
  if (tool === "get_recent_actions") {
    const n = (raw.match(/"session_id"/g) ?? []).length, types = [...new Set(raw.match(/"action_type": "(\w+)"/g)?.map((m) => m.split('"')[3]?.replace("_", " ")))];
    return `${n}${raw.endsWith("…") ? "+" : ""} recent actions: ${types.join(", ")}`;
  }
  if (tool === "get_linked_accounts") return `${grab("component_accounts") ?? 0} account(s) in its linked group`;
  if (tool === "get_address_activity") return `${grab("orders")} orders from ${grab("accounts")} account(s) to this address${grab("known_forwarder") === "true" ? " · known parcel forwarder" : ""}`;
  if (tool === "search_policy") return `Found ${list("doc_id").length ? list("doc_id").join(", ") : (raw.match(/"doc_id": "([^"]+)"/)?.[1] ?? "a section")}`;
  if (tool === "get_account_events") {
    const ev = [...raw.matchAll(/"event_type": "(\w+)"/g)].map((m) => m[1]!.replace(/_/g, " "));
    if (!ev.length) return "No recent events";
    const counts = Object.entries(ev.reduce<Record<string, number>>((a, e) => ({ ...a, [e]: (a[e] ?? 0) + 1 }), {}));
    const days = [...raw.matchAll(/"day": (\d+)/g)].map((m) => +m[1]!);
    return `${ev.length}${raw.endsWith("…") ? "+" : ""} events${days.length ? ` (latest on day ${Math.max(...days)})` : ""}: ${counts.map(([e, n]) => `${n} ${e}`).join(", ")}`;
  }
  if (tool === "place_hold") return grab("held") === "true" ? `Hold placed, approved by ${grab("approved_by")}` : grab("held") === "false" ? "Declined: nothing held" : "Waiting for your approval";
  return raw.length > 140 ? raw.slice(0, 140) + "…" : raw;
}

export function Investigate() {
  const ex = useApi(() => api.investigateExamples());
  const [acct, setAcct] = useState("");
  const [inv, setInv] = useState<Investigation | null>(null);
  const [shown, setShown] = useState(0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [reviewer, setReviewer] = useState("");

  // reveal the agent's steps one at a time, so the order of its work is visible
  useEffect(() => {
    if (!inv || shown >= inv.tool_calls.length) return;
    const t = setTimeout(() => setShown((n) => n + 1), window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 380);
    return () => clearTimeout(t);
  }, [inv, shown]);

  const run = async (id: string) => {
    const n = Number(id);
    if (!Number.isInteger(n) || n < 0) { setErr("Enter a whole-number account id."); return; }
    setAcct(id); setBusy(true); setErr(null); setInv(null); setShown(0);
    try { setInv(await api.investigate(n)); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  const decide = async (approve: boolean) => {
    if (!inv) return;
    setBusy(true);
    try {
      const next = await api.approveInvestigation(inv.thread_id, approve, reviewer || "unnamed");
      setShown(inv.tool_calls.length); setInv(next);
      toast.success(approve ? "Hold placed and recorded" : "Hold declined; nothing was changed");
    } catch (e) { toast.error((e as Error).message); }
    setBusy(false);
  };
  const done = inv && shown >= inv.tool_calls.length;

  return (
    <>
      <PageHeader title="Investigate an account">
        An agent works through one account the way an analyst would. Every tool it has only reads, except placing a
        hold, which stops and waits for you.
      </PageHeader>
      <Card className="mb-4">
        <CardHeader><CardTitle>Choose an account</CardTitle><CardDescription>Start with one of these, or type any account id.</CardDescription></CardHeader>
        <CardContent className="grid gap-4">
          {ex.loading && <LoadingBlock rows={1} height="h-16" />}
          {ex.error && <ErrorState message={ex.error} onRetry={ex.retry} />}
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {ex.data?.items.map((e) => (
              <button key={e.account_id} disabled={busy} onClick={() => void run(String(e.account_id))}
                className="rounded-lg border p-3 text-left transition-colors hover:border-ring hover:bg-accent disabled:opacity-50">
                <div className="font-medium tabular">Account {e.account_id}</div>
                <div className="text-xs text-muted-foreground">{ACTION_WORDS[e.action_type] ?? e.action_type} · {e.note}</div>
              </button>
            ))}
          </div>
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void run(acct); }}>
            <Input inputMode="numeric" placeholder="Account id" value={acct} onChange={(e) => setAcct(e.target.value)} className="max-w-xs" />
            <Button type="submit" disabled={busy}>{busy && !inv ? <Spinner /> : <Play />} Investigate</Button>
          </form>
          {err && <ErrorState message={err} />}
        </CardContent>
      </Card>

      {busy && !inv && <LoadingBlock rows={3} height="h-14" />}
      {inv && (
        <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
          <Card>
            <CardHeader><CardTitle>What the agent did</CardTitle>
              <CardDescription>{inv.live_llm ? `Driven by ${inv.model}` : inv.llm_error ? "Driven by the recorded planner" : "Driven by the recorded planner (no live LLM in this environment)"}</CardDescription>
              {inv.llm_error && <p className="mt-2 rounded-md border border-hold/40 bg-hold/10 px-3 py-2 text-sm text-foreground">{inv.llm_error}</p>}</CardHeader>
            <CardContent>
              <ol className="relative grid gap-0 border-l pl-6">
                {inv.tool_calls.slice(0, shown).map((t, i) => (
                  <li key={i} className="pb-5 animate-in fade-in slide-in-from-left-1">
                    <span className={`absolute -left-[9px] mt-1 flex size-4 items-center justify-center rounded-full border bg-background ${t.tool === "place_hold" ? "border-hold" : ""}`}>
                      {t.tool === "place_hold" ? <Hand className="size-2.5 text-hold" /> : <Check className="size-2.5 text-allow" />}
                    </span>
                    <div className="text-sm font-medium">{TOOL_WORDS[t.tool] ?? t.tool}
                      <span className="ml-2 font-mono text-xs text-muted-foreground">{Object.values(t.args).filter((v) => typeof v !== "string" || v.length < 30).join(", ")}</span></div>
                    <div className="mt-0.5 text-sm text-muted-foreground">{summarise(t.tool, t.result_summary)}</div>
                  </li>
                ))}
                {!done && <li className="flex items-center gap-2 pb-2 text-sm text-muted-foreground"><Spinner /> working…</li>}
              </ol>
            </CardContent>
          </Card>
          <div className="grid h-fit gap-4">
            {done && inv.awaiting_approval && inv.proposed_hold && (
              <Alert className="border-hold/50">
                <Hand className="text-hold" />
                <AlertTitle>The agent wants to hold session #{inv.proposed_hold.session_id}</AlertTitle>
                <AlertDescription className="grid gap-3">
                  <p>Rule {inv.proposed_hold.rule}. Nothing is held unless you approve.</p>
                  <Field><FieldLabel htmlFor="rv">Your name</FieldLabel><Input id="rv" value={reviewer} onChange={(e) => setReviewer(e.target.value)} /></Field>
                  <div className="flex gap-2">
                    <Button disabled={busy} onClick={() => void decide(true)}><Check /> Approve hold</Button>
                    <Button disabled={busy} variant="outline" onClick={() => void decide(false)}><X /> Decline</Button>
                  </div>
                </AlertDescription>
              </Alert>
            )}
            {done && !inv.awaiting_approval && (
              <Card>
                <CardHeader><CardTitle className="flex items-center gap-2"><Bot className="size-4" /> Summary</CardTitle></CardHeader>
                <CardContent className="grid gap-3">
                  <p className="text-sm leading-relaxed">{inv.summary}</p>
                  {inv.claims_unsupported.length
                    ? <Badge variant="destructive">Unsupported: {inv.claims_unsupported.join(", ")}</Badge>
                    : <Badge variant="outline" className="w-fit border-allow/40 text-allow"><CircleCheck /> {inv.claims_checked} facts checked against the tool results</Badge>}
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      )}
    </>
  );
}
