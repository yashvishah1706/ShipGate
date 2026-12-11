import { useEffect, useState } from "react";
import { api } from "../api";
import type { QueueItem, SessionResult } from "../types";
import { usd, words } from "../format";
import { SessionDetail } from "./SessionDetail";

export function ReviewView({ onAttested }: { onAttested: () => void }) {
  const [items, setItems] = useState<QueueItem[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [detail, setDetail] = useState<SessionResult | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.queue().then((q) => setItems(q.items)).catch((e: Error) => setErr(e.message));
  }, []);

  useEffect(() => {
    if (selected === null) return;
    let live = true;
    setLoading(true);
    setDetail(null);
    api.session(selected)
      .then((d) => live && setDetail(d))
      .catch((e: Error) => live && setErr(e.message))
      .finally(() => live && setLoading(false));
    return () => { live = false; };
  }, [selected]);

  return (
    <div className="review-grid">
      <div className="queue">
        {err && !items && <div className="empty">queue unavailable: {err}</div>}
        {!items && !err && <div className="empty">loading queue…</div>}
        {items?.map((i) => (
          <button key={i.session_id} className={`qrow ${selected === i.session_id ? "on" : ""}`}
                  onClick={() => setSelected(i.session_id)}>
            <div className="meta">
              <div className="act">{words(i.action_type)}{i.order_value_usd ? ` · ${usd(i.order_value_usd)}` : ""}</div>
              <div className="dim">#{i.session_id} · day {i.day} · {words(i.channel)}{i.has_transcript ? " · transcript" : ""}</div>
            </div>
            <span className={`pill ${i.expected}`}>{i.expected === "HOLD" ? "Hold" : i.expected === "ALLOW" ? "Release" : "Escalate"}</span>
          </button>
        ))}
      </div>
      <div className="detail">
        {selected === null && <div className="empty">Select a session from the queue.</div>}
        {loading && <div className="empty">running the agent on #{selected}…</div>}
        {detail && <SessionDetail d={detail} onAttested={onAttested} />}
      </div>
    </div>
  );
}
