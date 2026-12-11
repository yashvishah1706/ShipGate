// Plain words for what the system calls things. The interface never shows a
// rule code without saying what it means.
export const RULE_WORDS: Record<string, string> = {
  R_LOCK: "Account lock was on, or turned off by someone else just before",
  R_KBA_STALE: "Security answers matched an old address or email: reading from leaked data",
  R_KBA_CLEAN: "Perfect, fast security answers on an identity known to be in a breach",
  R_SE: "Pressure tactics in the call: urgency, 'I'm travelling', asking to skip steps",
  R_INS: "Store employee far from the customer, with no history of serving them",
  R_SIM: "SIM change right after a phone was delivered to a brand-new address",
  R_SHIP: "Delivery address is a parcel forwarder or receives orders from many accounts",
  R_AUTH: "Failed identity checks, then a quick pass",
  R_ORD: "Expensive order to an address added in the last day",
};

export const RULE_SHORT: Record<string, string> = {
  R_LOCK: "Account lock", R_KBA_STALE: "Leaked answers", R_KBA_CLEAN: "Too-perfect answers",
  R_SE: "Pressure on the call", R_INS: "Insider pattern", R_SIM: "SIM swap after delivery",
  R_SHIP: "Reshipping address", R_AUTH: "Failed then passed", R_ORD: "Big order, new address",
};

export const ACTION_WORDS: Record<string, string> = {
  sim_change: "SIM change",
  port_out: "Number transfer out",
  device_order: "Phone order",
  esim_partner_transfer: "eSIM transfer",
  line_add: "New line",
  address_change: "Address change",
};

export const KIND_WORDS: Record<string, string> = {
  real: "Real order",
  reshipping: "Attack: reshipping ring",
  identity_takeover: "Attack: account takeover",
  social_engineering: "Attack: talked past the agent",
  insider: "Attack: insider employee",
  lock_bypass: "Attack: lock turned off",
};

export const DECISION_WORDS: Record<string, string> = {
  HOLD: "Held for review",
  ALLOW: "Released",
  ABSTAIN: "Escalated",
};

export const usd = (v: number | null | undefined) =>
  v == null ? "" : "$" + Math.round(v).toLocaleString("en-US");

export const pct = (v: number | null | undefined, d = 1) => (v == null ? "" : `${v.toFixed(d)}%`);

export function daysUntil(isoDate: string, now = new Date()): number {
  const t = new Date(isoDate + "T00:00:00-05:00").getTime();
  return Math.ceil((t - now.getTime()) / 86400000);
}
