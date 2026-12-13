import { lazy, Suspense } from "react";
import { ArrowRight, BookOpenText, Network, Radar, SearchCheck, ShieldCheck } from "lucide-react";
import { real } from "@/api";
import { useApi } from "@/lib/useApi";
import { useCountUp } from "@/lib/useCountUp";
import { daysUntil } from "@/lib/words";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

const SignalSphere = lazy(() => import("@/gl/SignalSphere").then((m) => ({ default: m.SignalSphere })));
const ComplaintField = lazy(() => import("@/gl/ComplaintField").then((m) => ({ default: m.ComplaintField })));

type Any = any;  // eslint-disable-line @typescript-eslint/no-explicit-any

function Count({ to, decimals = 0, suffix = "" }: { to: number; decimals?: number; suffix?: string }) {
  const { ref, v } = useCountUp(to);
  return <span ref={ref} className="tabular">{v.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}{suffix}</span>;
}

const STEPS = [
  { icon: Radar, title: "Counts what's happening right now", body: "Orders to the same address, accounts sharing a card or phone, failed logins. Live from Redis, in milliseconds." },
  { icon: BookOpenText, title: "Finds the rule that applies", body: "Searches the company policy and the FCC's own rules, and only uses limits that carry a valid signature." },
  { icon: ShieldCheck, title: "Holds, or lets it through", body: "If a rule fires, the phone does not ship and the SIM does not move until a person approves. No answer means hold." },
  { icon: SearchCheck, title: "Shows its working", body: "Every decision quotes the paragraph it rests on, and a checker confirms the quote really supports it." },
];

export function Overview() {
  const o = useApi(() => real.overview()).data as Any;
  const days = daysUntil("2026-12-17");
  const go = (h: string) => { window.location.hash = h; };
  return (
    <div className="-mt-px">
      {/* hero */}
      <section className="relative isolate flex min-h-[calc(100vh-3.5rem)] flex-col justify-center overflow-hidden bg-[radial-gradient(ellipse_at_center,oklch(0.22_0.05_280)_0%,oklch(0.12_0.02_265)_55%,oklch(0.09_0.01_260)_100%)] text-white">
        <Suspense fallback={null}><SignalSphere /></Suspense>
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_30%,oklch(0.09_0.01_260/0.85)_80%)]" />
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_55%_35%_at_50%_52%,oklch(0.08_0.02_270/0.55),transparent)]" />
        <div className="relative z-10 mx-auto w-full max-w-6xl px-6 py-24 text-center">
          {days > 0 && (
            <Badge variant="outline" className="mb-8 border-amber-300/40 bg-amber-300/10 px-3 py-1 text-amber-200 backdrop-blur">
              The FCC's SIM-swap rules become mandatory in {days} days
            </Badge>
          )}
          <h1 className="mx-auto max-w-5xl text-5xl leading-[0.95] font-semibold tracking-[-0.04em] text-balance md:text-7xl lg:text-[88px]">
            Stop the SIM swap
            <span className="block bg-gradient-to-r from-amber-200 via-amber-400 to-violet-400 bg-clip-text text-transparent">before the phone ships.</span>
          </h1>
          <p className="mx-auto mt-7 max-w-2xl text-lg text-white/80 [text-shadow:0_1px_12px_rgb(0_0_0/0.8)] md:text-xl">
            ShipGate checks every SIM change, number transfer and phone order in milliseconds, holds the risky ones for a
            person, and quotes the federal rule behind every hold.
          </p>
          <div className="mt-10 flex flex-wrap justify-center gap-3">
            <Button size="lg" className="h-12 rounded-full px-6 text-base" onClick={() => go("live")}>Watch it decide live <ArrowRight /></Button>
            <Button size="lg" variant="outline" className="h-12 rounded-full border-white/20 bg-white/5 px-6 text-base text-white backdrop-blur hover:bg-white/10 hover:text-white" onClick={() => go("law")}>Ask the FCC rules</Button>
            <Button size="lg" variant="outline" className="h-12 rounded-full border-white/20 bg-white/5 px-6 text-base text-white backdrop-blur hover:bg-white/10 hover:text-white" render={<a href="/presentation/" />}>Take the 3D tour</Button>
          </div>
          <p className="mt-6 text-xs text-white/55 [text-shadow:0_1px_8px_rgb(0_0_0/0.9)]">Each point that flares amber and sinks is an action being held.</p>
        </div>
        <div className="relative z-10 w-full border-t border-white/10 bg-black/30 backdrop-blur-md md:absolute md:inset-x-0 md:bottom-0">
          <div className="mx-auto grid max-w-6xl grid-cols-2 gap-6 px-6 py-5 text-left md:grid-cols-4">
            {[
              { k: "real orders streamed through it", v: o?.orders?.real_orders, d: 0 },
              { k: "real FCC phone complaints analysed", v: o?.complaints?.rows, d: 0 },
              { k: "real card transactions scored", v: o?.payrisk?.transactions, d: 0 },
              { k: "of attacks held in the real-order run", v: o?.orders?.chain_recall_pct, d: 1, s: "%" },
            ].map((x) => (
              <div key={x.k}>
                <div className="text-2xl font-semibold text-white md:text-3xl">{x.v != null ? <Count to={x.v} decimals={x.d} suffix={x.s ?? ""} /> : "—"}</div>
                <div className="text-xs text-white/55">{x.k}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* how it works */}
      <section className="mx-auto max-w-6xl px-6 py-24">
        <p className="text-sm font-medium text-primary">How it works</p>
        <h2 className="mt-2 max-w-3xl text-4xl font-semibold tracking-tight md:text-5xl">Four checks, in the time it takes to load a page.</h2>
        <div className="mt-12 grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {STEPS.map((s, i) => (
            <div key={s.title} className="group relative overflow-hidden rounded-2xl border bg-card p-6 transition-all duration-300 hover:-translate-y-1 hover:border-primary/40 hover:shadow-[0_20px_60px_-20px] hover:shadow-primary/30">
              <div className="absolute -top-16 -right-16 size-40 rounded-full bg-primary/10 blur-2xl transition-opacity duration-500 group-hover:opacity-100 opacity-0" />
              <div className="flex size-10 items-center justify-center rounded-xl bg-primary/15 text-primary"><s.icon className="size-5" /></div>
              <div className="mt-1 text-xs text-muted-foreground">Step {i + 1}</div>
              <h3 className="mt-4 text-lg font-semibold">{s.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{s.body}</p>
            </div>
          ))}
        </div>
      </section>

      {/* real complaints as a field */}
      {o?.complaints && (
        <section className="relative overflow-hidden border-y bg-[oklch(0.11_0.015_262)] text-white">
          <div className="mx-auto grid max-w-6xl items-center gap-10 px-6 py-20 lg:grid-cols-[0.9fr_1.1fr]">
            <div>
              <p className="text-sm font-medium text-amber-300">Real FCC data</p>
              <h2 className="mt-2 text-4xl font-semibold tracking-tight md:text-5xl">Number-theft complaints are climbing.</h2>
              <p className="mt-5 text-white/65">Every point is a slice of a state; its height is how many wireless number-portability complaints that
                state filed with the FCC since January 2025, per resident. The brightest are where people report it most.</p>
              <div className="mt-8 grid grid-cols-2 gap-6">
                <div><div className="text-4xl font-semibold text-amber-300"><Count to={o.complaints.number_portability_2026_vs_2025["2026_to_date"]} /></div><div className="text-sm text-white/55">complaints in 2026 so far</div></div>
                <div><div className="text-4xl font-semibold"><Count to={o.complaints.number_portability_2026_vs_2025["2025"]} /></div><div className="text-sm text-white/55">in all of 2025</div></div>
              </div>
              <Button variant="outline" className="mt-8 rounded-full border-white/20 bg-white/5 text-white hover:bg-white/10 hover:text-white" onClick={() => go("real")}>See all the real data <ArrowRight /></Button>
            </div>
            <div className="relative h-[420px] [mask-image:radial-gradient(ellipse_at_center,black_55%,transparent_80%)] md:h-[480px]">
              <Suspense fallback={null}><ComplaintField counts={o.complaints.states_wireless_since_2025} /></Suspense>
            </div>
          </div>
        </section>
      )}

      {/* where to go */}
      <section className="mx-auto max-w-6xl px-6 py-24">
        <h2 className="text-3xl font-semibold tracking-tight md:text-4xl">See it for yourself</h2>
        <div className="mt-8 grid gap-4 md:grid-cols-3">
          {[
            { h: "investigate", icon: SearchCheck, t: "Investigate an account", b: "An agent works through one account step by step, and asks before it holds anything." },
            { h: "rings", icon: Network, t: "Fraud rings in 3D", b: "Groups tied together by a shared card or device, with fraud lit up in amber." },
            { h: "proof", icon: ShieldCheck, t: "How we know it works", b: "Every claim on this site, with the measurement behind it." },
          ].map((c) => (
            <button key={c.h} onClick={() => go(c.h)} className="group rounded-2xl border bg-card p-6 text-left transition-all duration-300 hover:-translate-y-1 hover:border-primary/40">
              <c.icon className="size-5 text-primary" />
              <div className="mt-4 flex items-center gap-2 text-lg font-semibold">{c.t}<ArrowRight className="size-4 transition-transform group-hover:translate-x-1" /></div>
              <p className="mt-2 text-sm text-muted-foreground">{c.b}</p>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
