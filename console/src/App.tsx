import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import type { Health } from "./types";
import { ReviewView } from "./components/ReviewView";
import { InvestigateView } from "./components/InvestigateView";
import { AuditView } from "./components/AuditView";

type Tab = "review" | "investigate" | "audit";

export function App() {
  const [tab, setTab] = useState<Tab>("review");
  const [health, setHealth] = useState<Health | null>(null);
  const [healthErr, setHealthErr] = useState(false);

  const refreshHealth = useCallback(() => {
    api.health().then(setHealth).catch(() => setHealthErr(true));
  }, []);
  useEffect(refreshHealth, [refreshHealth]);

  return (
    <>
      <header>
        <h1>ShipGate</h1>
        <span className="sub">hold review — every decision cites the section it rests on</span>
        <nav>
          {(["review", "investigate", "audit"] as const).map((t) => (
            <button key={t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>{t}</button>
          ))}
        </nav>
        <span className="health">
          {health?.ok
            ? `${health.chunks.toLocaleString()} policy chunks · ${health.signed_thresholds} signed thresholds · ${health.sessions.toLocaleString()} sessions · ${health.attestations} attested`
            : healthErr || health ? "unavailable" : "…"}
        </span>
      </header>
      {tab === "review" && <ReviewView onAttested={refreshHealth} />}
      {tab === "investigate" && <InvestigateView />}
      {tab === "audit" && <AuditView />}
    </>
  );
}
