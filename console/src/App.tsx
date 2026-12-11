import { useEffect, useState } from "react";
import { Live } from "./views/Live";
import { Law } from "./views/Law";
import { RealData } from "./views/RealData";
import { Rings } from "./views/Rings";
import { Proof } from "./views/Proof";
import { ReviewView } from "./components/ReviewView";
import { InvestigateView } from "./components/InvestigateView";

const VIEWS = [
  { id: "live", name: "Live", hint: "watch it decide" },
  { id: "review", name: "Review queue", hint: "approve or release" },
  { id: "investigate", name: "Investigate", hint: "one account" },
  { id: "law", name: "The rules", hint: "FCC, eCFR, NIST" },
  { id: "rings", name: "Rings", hint: "3D, real cards" },
  { id: "real", name: "Real data", hint: "three datasets" },
  { id: "proof", name: "Proof", hint: "measurements" },
] as const;
type Id = (typeof VIEWS)[number]["id"];

const fromHash = (): Id => {
  const h = window.location.hash.slice(1);
  return (VIEWS.find((v) => v.id === h)?.id ?? "live") as Id;
};

export function App() {
  const [view, setView] = useState<Id>(fromHash);
  useEffect(() => {
    const on = () => setView(fromHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  useEffect(() => { document.title = `ShipGate: ${VIEWS.find((v) => v.id === view)?.name}`; }, [view]);
  return (
    <div className="shell">
      <nav className="rail" aria-label="Sections">
        <div className="brand">ShipGate</div>
        <div className="brand-sub">Holds a SIM swap, number transfer or phone order until it is safe, and shows the rule behind every hold.</div>
        {VIEWS.map((v) => (
          <button key={v.id} aria-current={view === v.id ? "page" : undefined} onClick={() => { window.location.hash = v.id; }}>
            <span>{v.name}</span><span className="hint">{v.hint}</span>
          </button>
        ))}
        <div className="rail-foot">Built by Yashvi Shah. Customer accounts are test data; regulations, complaints, store orders and card transactions are real.</div>
      </nav>
      <main>
        {view === "live" && <Live />}
        {view === "review" && <><h1>Review queue</h1><p className="lede">Run the decision agent on any queued action, read the evidence and the law, then approve or release. Every outcome is written to a tamper-evident log.</p><ReviewView onAttested={() => {}} /></>}
        {view === "investigate" && <InvestigateView />}
        {view === "law" && <Law />}
        {view === "rings" && <Rings />}
        {view === "real" && <RealData />}
        {view === "proof" && <Proof />}
      </main>
    </div>
  );
}
