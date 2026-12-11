import { useEffect, useState } from "react";
import { real } from "../api";
import type { Json, PayRow } from "../types";
import { HBar, StateMap, YearLines } from "../components/Charts";
import { KIND_WORDS, pct, usd } from "../lib/words";

type Any = any;  // eslint-disable-line @typescript-eslint/no-explicit-any

export function RealData() {
  const [o, setO] = useState<Json | null>(null);
  const [pay, setPay] = useState<{ available: boolean; items: PayRow[]; note?: string } | null>(null);
  useEffect(() => { real.overview().then(setO).catch(() => setO({})); real.payrisk().then(setPay).catch(() => {}); }, []);
  if (!o) return <p className="empty">Loading real data…</p>;
  const c = o.complaints as Any, p = o.payrisk as Any, ord = o.orders as Any;
  return (
    <>
      <h1>Tested on real data</h1>
      <p className="lede">Three public datasets, each answering a question a fraud team would ask before trusting
        a system like this. Every number on this page comes from a script in the repository.</p>

      {c && (
        <section style={{ marginBottom: 40 }}>
          <h2>Is the problem growing? FCC consumer complaints</h2>
          <p className="lede">{c.rows.toLocaleString()} real phone complaints filed with the FCC, {c.first.slice(0, 4)} to {c.last},
            under the four issues closest to account takeover. Number-portability complaints so far in 2026:
            {" "}<strong>{c.number_portability_2026_vs_2025?.["2026_to_date"].toLocaleString()}</strong>, against
            {" "}{c.number_portability_2026_vs_2025?.["2025"].toLocaleString()} in all of 2025. A complaint is not a confirmed
            fraud, and filing volumes also move with the FCC's own forms.</p>
          <div className="grid2">
            <div className="panel"><h3>Complaints per year</h3><YearLines data={c.yearly} partialLast={String(new Date(c.last).getFullYear())} />
              <p className="small">* {c.last.slice(0, 4)} runs to {c.last}.</p></div>
            <div className="panel"><h3>Wireless number-portability complaints per resident, 2025 onward</h3><StateMap counts={c.states_wireless_since_2025} /></div>
          </div>
          <p className="small">Source: <a href={c.source} target="_blank" rel="noreferrer">FCC Consumer Complaints Data</a>. The dataset carries no complaint text.</p>
        </section>
      )}

      {p && (
        <section style={{ marginBottom: 40 }}>
          <h2>Can it spot payment fraud it has never seen? IEEE-CIS transactions</h2>
          <p className="lede">{p.transactions.toLocaleString()} real e-commerce transactions from Vesta, {p.fraud.toLocaleString()} of
            them confirmed fraud. Trained on the first three quarters of the timeline, tested on the last quarter, so every
            test transaction happened after everything the model learned from.</p>
          <div className="grid2">
            <div className="panel">
              <h3>If analysts can review a fixed share of transactions</h3>
              <table>
                <thead><tr><th>Review</th><th className="r">Fraud caught</th><th className="r">Reviews that are fraud</th><th className="r">Fraud dollars caught</th></tr></thead>
                <tbody>
                  {["0.5", "1", "2", "5"].map((b) => {
                    const r = p.model[`review_${b}pct`];
                    return <tr key={b}><td>{b}% of traffic</td><td className="r">{pct(r.fraud_recall_pct)}</td><td className="r">{pct(r.precision_pct)}</td><td className="r">{pct(r.fraud_dollars_caught_pct)}</td></tr>;
                  })}
                </tbody>
              </table>
              <p className="small" style={{ marginTop: 10 }}>Ranking quality (ROC AUC) {p.model.roc_auc} on unseen weeks, holding between
                {" "}{Math.min(...p.model.roc_auc_by_test_block)} and {Math.max(...p.model.roc_auc_by_test_block)} across them.
                A model that only sees amount and card type scores {p.baseline_amount_and_card_type.roc_auc}.</p>
            </div>
            <div className="panel">
              <h3>Do linked groups carry more fraud?</h3>
              <p className="small">Card holders joined when they share a device fingerprint, or an email domain with the same billing zip and distance.</p>
              {Object.entries(p.linkage_fraud_rate_by_component_size as Record<string, Any>).map(([k, v]) => (
                <HBar key={k} label={`${k} card holder${k === "1" ? "" : "s"} linked`} value={v.fraud_rate_pct} max={7}
                      hold={k === ">20"} right={pct(v.fraud_rate_pct, 2)} />
              ))}
              <p className="small" style={{ marginTop: 10 }}>Large groups are {(p.linkage_fraud_rate_by_component_size[">20"].fraud_rate_pct / p.linkage_fraud_rate_by_component_size["1"].fraud_rate_pct).toFixed(1)}x
                as likely to be fraud. But adding group size to the model moved its score only from {p.model_without_linkage.roc_auc} to {p.model.roc_auc}:
                the other signals already carry most of it. Honest result: linkage helps an analyst see a ring, not the model rank it.</p>
            </div>
          </div>
          {pay?.available && (
            <>
            <h3 style={{ marginTop: 22 }}>Test-week transactions across the whole risk range</h3>
            <p className="small">Twelve transactions spread from highest to lowest score. "Reasons" are the fields that pushed
              the score most; names like V258 and C13 are Vesta's anonymised fields, published without definitions.</p>
            <div className="panel" style={{ padding: 0 }}>
              <table>
                <thead><tr><th>Transaction</th><th className="r">Amount</th><th>Card</th><th>Email</th><th className="r">Risk</th><th>Biggest reasons</th><th>Truth</th></tr></thead>
                <tbody>
                  {pay.items.filter((_, i, a) => i % Math.floor(a.length / 12) === 0).slice(0, 12).map((r) => (
                    <tr key={r.id}><td className="tab">{r.id}</td><td className="r tab">{usd(r.amount_usd)}</td>
                      <td className="small">{r.card_network} {r.card_type}</td><td className="small">{r.email_domain}</td>
                      <td className="r tab">{(r.score * 100).toFixed(0)}</td>
                      <td className="small">{r.reasons.slice(0, 3).map((x) => x.feature).join(", ")}</td>
                      <td>{r.is_fraud ? <span className="warn">fraud</span> : <span className="small">genuine</span>}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
            </>
          )}
          {pay && !pay.available && <p className="small">{pay.note}</p>}
          <p className="small">Source: IEEE-CIS Fraud Detection, Kaggle (Vesta). Used under the competition's rules; the data is not redistributed here.</p>
        </section>
      )}

      {ord && (
        <section>
          <h2>Does it stay quiet on honest customers? Real store orders</h2>
          <p className="lede">{ord.real_orders.toLocaleString()} real orders from a UK online store ({ord.real_period[0]} to {ord.real_period[1]},
            {" "}{ord.named_customers.toLocaleString()} customers) streamed through Kafka, Redis and the decision agent at
            {" "}{Math.round(ord.throughput_per_s)} a second, with {ord.attack_chains_injected} attacks mixed in.</p>
          <div className="grid2">
            <div className="panel">
              <div className="num" style={{ color: "var(--hold)" }}>{pct(ord.real_false_hold_rate_pct)}</div>
              <p>of honest orders were held. All of them by one rule: an expensive order to an address added that day.
                {" "}{Math.round((100 * ord.real_holds_that_were_first_orders) / ord.real_orders_held)}% were a customer's first order.
                This store sells wholesale, so its first orders are large (median held order {usd(ord.real_held_value_usd_median)}).
                The rule was set for phone orders; on this traffic it needs its own limit. That is what testing on real data is for.</p>
            </div>
            <div className="panel">
              <h3>Attacks caught, by kind ({pct(ord.chain_recall_pct)} overall)</h3>
              {Object.entries(ord.chains_caught_by_type as Record<string, string>).map(([k, v]) => {
                const [a, b] = v.split("/").map(Number);
                return <HBar key={k} label={(KIND_WORDS[k] ?? k).replace("Attack: ", "")} value={a!} max={b!} hold right={v} />;
              })}
              <p className="small" style={{ marginTop: 10 }}>The weak spot is the same as on test data: callers who talk past the agent without leaving the usual traces.</p>
            </div>
          </div>
          <p className="small" style={{ marginTop: 10 }}>Source: <a href="https://archive.ics.uci.edu/dataset/502/online+retail+ii" target="_blank" rel="noreferrer">UCI Online Retail II</a>.
            The store's data has no fraud labels and no addresses: each customer is given one home address, and the attacks are added.</p>
        </section>
      )}
    </>
  );
}
