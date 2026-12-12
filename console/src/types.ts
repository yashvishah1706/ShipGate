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
  review?: { action: "approve_hold" | "reject_hold" | "decline_hold"; reviewer: string | null; at: string | null; seq: number } | null;
}

export interface DecisionRecord {
  seq: number; digest: string; prev: string;
  session_id: number | null; action: "approve_hold" | "reject_hold" | "decline_hold" | string;
  reviewer: string | null; reason: string | null; cited: string | null;
  agent_decision: Decision | null; agent_rules: string[] | null;
  source: string; at: string | null;
}
export interface Decisions {
  chain_intact: boolean; records_checked: number;
  counts: { held: number; released: number; declined: number };
  items: DecisionRecord[]; storage: "temporary" | "file";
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
  regulatory_basis?: RegBasis;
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
  llm_error?: string;
  tool_calls: ToolCall[];
  summary: string;
  claims_checked: number;
  claims_unsupported: string[];
  proposed_hold: { session_id: number; rule: string } | null;
  awaiting_approval: boolean;
  thread_id: string;
}

// ---- real-data side ----
export interface Reference { citation: string; quote: string; source: string }
export interface RegBasis {
  rules: Array<{ rule: string; why: string; references: Reference[]; federal_rule: boolean }>;
  obligations: Array<{ citation: string; requirement: string }>;
  compliance_dates: Record<string, string>;
}
export interface ReplayItem {
  key: string;
  kind: string;
  action_type: string;
  day: number;
  minute: number;
  account_id: number;
  value_usd: number | null;
  decision: Decision;
  fired: string[];
  citations: string[];
  online_features: Record<string, number> | null;
  agent_ms: number | null;
}
export interface ReplayCase extends ReplayItem { regulatory_basis: RegBasis }
export interface RegHit {
  citation: string; doc_id: string; status: string; version?: string; heading: string;
  quote: string; text: string; source: string; score: number;
}
export interface PayRow {
  id: number; day: number; hour: number; amount_usd: number; product: string; card_network: string;
  card_type: string; email_domain: string; device: string; linked_holders: number; score: number;
  is_fraud: number; reasons: Array<{ feature: string; push: number }>;
}
export interface Ring {
  id: number; holders: number; fraud_transactions: number; transactions: number;
  nodes: Array<{ id: number; tx: number; fraud: number; amount: number; network?: string; email?: string;
    held?: number; tenure_days?: number; fraud_type?: string }>;
  edges: Array<{ a: number; b: number; via: string }>;
}
export type Json = Record<string, unknown>;
