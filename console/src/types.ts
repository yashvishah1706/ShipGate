// Shapes returned by the FastAPI service (shipgate/api.py). Kept narrow on
// purpose: a field the console does not read is not declared here.

export type Decision = "HOLD" | "ALLOW" | "ABSTAIN";

export interface Health {
  ok: boolean;
  chunks: number;
  sessions: number;
  signed_thresholds: number;
  attestations: number;
  error?: string;
}

export interface QueueItem {
  session_id: number;
  day: number;
  channel: string;
  action_type: string;
  order_value_usd: number | null;
  has_transcript: boolean;
  expected: Decision;
}

export interface Citation {
  chunk_id: string;
  doc_id: string;
  citation: string;
  status: string;
  text: string;
}

export type Evidence = Record<string, string | number | boolean | null>;

export interface SessionResult {
  session_id: number;
  evidence: Evidence;
  transcript: string | null;
  decision: Decision;
  fired: string[];
  route: string;
  finding: string;
  grounded: boolean;
  unsupported: string[];
  stale_citation: boolean;
  recovered_markers: number;
  thresholds_recovered: Record<string, number>;
  threshold_source: string | null;
  untrusted_in_top3: boolean;
  citations: Citation[];
}

export interface ReviewBody {
  reviewer: string;
  action: "approve_hold" | "reject_hold";
  reason: string;
  cited_doc_id: string | null;
}

export interface Attestation {
  chain_intact: boolean;
  records_checked: number;
  recent: Array<{
    seq: number;
    prev: string;
    digest: string;
    record: { session_id: number; reviewer: string; action: string; source?: string };
  }>;
}

export interface ToolCall {
  tool: string;
  args: Record<string, unknown>;
  result_summary: string;
}

export interface Investigation {
  account_id: number;
  model: string;
  live_llm: boolean;
  tool_calls: ToolCall[];
  summary: string;
  claims_checked: number;
  claims_unsupported: string[];
  proposed_hold: { session_id: number; rule: string } | null;
  awaiting_approval: boolean;
  thread_id: string;
}
