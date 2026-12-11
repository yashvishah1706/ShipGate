import type { Evidence } from "./types";

export const words = (s: string) => s.replace(/_/g, " ");

export const usd = (v: unknown) =>
  typeof v === "number" ? "$" + Math.round(v).toLocaleString("en-US") : "—";

const or = (v: unknown, unit = "") =>
  v === null || v === undefined ? "—"
    : `${typeof v === "number" && !Number.isInteger(v) ? Number(v.toFixed(1)) : String(v)}${unit}`;

/** The evidence rows a reviewer reads, in the order they reason about them. */
export function evidenceRows(ev: Evidence, recoveredMarkers: number): Array<[string, string]> {
  return [
    ["action", or(ev.action_type)],
    ["channel", or(ev.channel)],
    ["day", or(ev.day)],
    ["order value", usd(ev.order_value_usd)],
    ["destination age", or(ev.ship_addr_added_h_before, " h")],
    ["orders at destination / accounts (30d)", `${or(ev.addr_orders_30d)} / ${or(ev.addr_accounts_30d)}`],
    ["known forwarder", ev.addr_is_forwarder ? "yes" : "no"],
    ["failed-then-passed auth", or(ev.auth_failed_then_passed_min, " min")],
    ["lock in force", ev.lock_in_force_at_action ? "YES" : "no"],
    ["lock disabled before", ev.lock_disabled_min_before == null ? "—"
      : `${String(ev.lock_disabled_min_before)} min (by owner: ${String(ev.lock_disabled_by_owner)})`],
    ["delivery → action", or(ev.delivery_to_action_h, " h")],
    ["employee", ev.rep_id == null ? "—"
      : `rep ${String(ev.rep_id)} · ${or(ev.rep_distance_mi)} mi · prior history: ${String(ev.rep_prior_relationship)}`],
    ["indicators recovered from contact", String(recoveredMarkers)],
    ["identity data in exposed set", ev.identity_in_exposed_set ? "YES" : "no"],
    ["knowledge check", ev.kba_performed
      ? `${or(ev.kba_fields_correct)}/${or(ev.kba_fields_asked)} fields, first-try pass: ${String(ev.kba_first_try_pass)}, ${or(ev.kba_latency_s, "s")}`
      : "—"],
    ["answer matched superseded profile", or(ev.answer_matched_superseded_profile_age_d, " days old")],
    ["linked accounts in component", or(ev.linked_component_accounts)],
  ];
}

/** A release without a cited section is itself a control failure; mirror the API rule. */
export function reviewError(action: "approve_hold" | "reject_hold", reason: string, doc: string): string | null {
  if (!reason.trim()) return "a reason is required";
  if (action === "reject_hold" && !doc.trim()) return "a release must cite the section relied upon";
  return null;
}
