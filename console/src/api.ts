import type { Attestation, Decisions, Health, Investigation, QueueItem, ReviewBody, SessionResult } from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function j<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  if (!r.ok) {
    const body = (await r.json().catch(() => ({}))) as { detail?: string };
    throw new ApiError(r.status, body.detail || `The server returned an error (${r.status}${r.statusText ? " " + r.statusText : ""}). Try again in a moment.`);
  }
  return (await r.json()) as T;
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  health: () => j<Health>("/api/health"),
  queue: (limit = 60) => j<{ count: number; items: QueueItem[] }>(`/api/queue?limit=${limit}`),
  session: (id: number) => j<SessionResult>(`/api/session/${id}`),
  review: (id: number, body: ReviewBody) => j<{ attested: boolean; seq: number; digest: string }>(`/api/review/${id}`, post(body)),
  decisions: () => j<Decisions>("/api/decisions"),
  attestation: (limit = 15) => j<Attestation>(`/api/attestation?limit=${limit}`),
  investigateExamples: () => j<{ items: Array<{ account_id: number; note: string; action_type: string }> }>("/api/investigate/examples"),
  investigate: (accountId: number) => j<Investigation>(`/api/investigate/${accountId}`, post({})),
  approveInvestigation: (threadId: string, approve: boolean, reviewer: string) =>
    j<Investigation>(`/api/investigate/resume/${threadId}`, post({ approve, reviewer })),
};

import type { PayRow, RegHit, ReplayCase, ReplayItem, Ring, Json } from "./types";

export const real = {
  overview: () => j<Json>("/api/real/overview"),
  replay: (offset: number, limit = 300) =>
    j<{ total: number; items: ReplayItem[]; source?: string }>(`/api/real/replay?offset=${offset}&limit=${limit}`),
  replayCase: (key: string) => j<ReplayCase>(`/api/real/replay/${encodeURIComponent(key)}`),
  search: (q: string, currentOnly: boolean) =>
    j<{ items: RegHit[] }>(`/api/real/regulation/search?q=${encodeURIComponent(q)}&current_only=${currentOnly}`),
  changed: () => j<{ items: Array<{ citation: string; before: string | null; now: string | null }> }>("/api/real/regulation/changed"),
  payrisk: () => j<{ available: boolean; items: PayRow[]; note?: string }>("/api/real/payrisk/sample?limit=3000"),
  rings: () => j<{ available: boolean; source?: "ieee" | "test"; items: Ring[]; note?: string }>("/api/real/rings"),
  recordkeeping: () => j<Json>("/api/real/recordkeeping"),
  proof: () => j<Json>("/api/proof"),
};
