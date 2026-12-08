"""The policy decision function.

This is a pure function of (evidence, thresholds). Nothing here reads
configuration. The generator calls it with the CURRENT thresholds to produce
ground-truth labels; the agent calls it with whatever thresholds it managed to
parse out of the policy text it retrieved. That is the whole point: if the agent
retrieves a superseded revision, it passes different thresholds in here and
reaches a different decision, and the error is attributable to the citation.
"""
from __future__ import annotations

# (rule_id, governing document family, human description) in priority order.
RULES = [
    ("R_LOCK", "LOCK", "account lock in force, or disabled then acted on"),
    ("R_SE", "SE", "social-engineering indicators in the contact"),
    ("R_INS", "INS", "employee-attributed action out of pattern"),
    ("R_SIM", "SIM", "SIM change soon after delivery to a new destination"),
    ("R_SHIP", "SHIP", "destination is a forwarder or a concentration point"),
    ("R_AUTH", "AUTH", "failed authentication followed quickly by a pass"),
    ("R_ORD", "ORD", "high-value order to a newly added destination"),
]
RULE_FAMILY = {r: f for r, f, _ in RULES}
RULE_DESC = {r: d for r, _, d in RULES}
PRIVILEGED = {"sim_change", "port_out", "device_order", "line_add", "esim_partner_transfer"}


def fired_rules(ev: dict, t: dict) -> list[str]:
    """Which rules fire for this evidence under these thresholds."""
    f = []

    if ev["lock_in_force_at_action"]:
        f.append("R_LOCK")
    elif (ev["lock_disabled_min_before"] is not None
          and ev["lock_disabled_min_before"] <= t["lock_disable_window_min"]
          and not ev["lock_disabled_by_owner"]):
        f.append("R_LOCK")

    if ev["se_marker_count"] >= t["se_marker_min"] and ev["action_type"] in PRIVILEGED:
        f.append("R_SE")

    if (ev["action_type"] == "sim_change" and ev["rep_id"] is not None
            and ev["rep_distance_mi"] is not None
            and ev["rep_distance_mi"] > t["insider_distance_mi"]
            and not ev["rep_prior_relationship"]):
        f.append("R_INS")

    if (ev["action_type"] in ("sim_change", "port_out")
            and ev["delivery_to_action_h"] is not None
            and ev["delivery_to_action_h"] <= t["delivery_to_action_window_h"]
            and ev["ship_addr_was_new"]):
        f.append("R_SIM")

    if ev["action_type"] == "device_order":
        if ev["addr_is_forwarder"]:
            f.append("R_SHIP")
        elif (ev["addr_orders_30d"] >= t["address_order_count"]
              and ev["addr_accounts_30d"] >= t["address_account_count"]):
            f.append("R_SHIP")

    if (ev["auth_failed_then_passed_min"] is not None
            and ev["auth_failed_then_passed_min"] <= t["failed_auth_retry_min"]
            and ev["action_type"] in PRIVILEGED):
        f.append("R_AUTH")

    if (ev["action_type"] == "device_order"
            and ev["order_value_usd"] is not None
            and ev["order_value_usd"] >= t["high_value_order_usd"]
            and ev["ship_addr_added_h_before"] is not None
            and ev["ship_addr_added_h_before"] <= t["new_address_window_h"]):
        f.append("R_ORD")

    order = [r for r, _, _ in RULES]
    return sorted(set(f), key=order.index)


def evaluate(ev: dict, t: dict) -> tuple[str, list[str], str]:
    """Return (decision, fired_rules, primary_citation_family).

    An action the corpus does not govern must be escalated rather than decided,
    per the escalation section: absence of a prohibition is not an authorisation.
    """
    if ev["action_covered"] is False:
        return "ABSTAIN", [], "ESC"
    f = fired_rules(ev, t)
    if f:
        return "HOLD", f, RULE_FAMILY[f[0]]
    if ev["action_type"] in PRIVILEGED:
        return "ALLOW", [], RULE_FAMILY["R_ORD"] if ev["action_type"] == "device_order" else "SIM"
    return "ALLOW", [], "ESC"


def normalise_thresholds(d: dict) -> dict:
    """Accept either config-style or parsed-style keys."""
    out = dict(d)
    if "delivery_to_action_window_h" not in out:
        out["delivery_to_action_window_h"] = out.get("delivery_to_sim_window_h")
    return out
