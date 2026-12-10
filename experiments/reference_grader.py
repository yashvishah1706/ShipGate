"""Tier-2 grader, written independently of shipgate.policy.

This file deliberately does not import the policy module or the config
thresholds. It reads the current policy documents off disk, pulls the numbers
out with its own parsing approach, and re-derives the required decision with its
own conditionals. It then checks, claim by claim, that what the agent asserted
is actually supported by the text of the chunk the agent cited.

If this grader and the cheap tier-1 grader disagree, the cheap one is not
trustworthy at scale. That disagreement rate is the number that licenses using
tier 1 on all 50,000 cases.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from shipgate.config import CORPUS_DIR  # noqa: E402  (paths only, no thresholds)

_NUM = r"(\d+)"


def _load_current_docs() -> dict[str, str]:
    docs = {}
    for line in open(CORPUS_DIR / "docs.jsonl"):
        d = json.loads(line)
        if d["status"] == "current":
            docs[d["doc_id"]] = d["body"]
    return docs


def _ints_after(text: str, *phrases: str) -> list[int]:
    """Every integer that appears within 80 characters after any of the phrases."""
    found = []
    low = text.lower()
    for ph in phrases:
        for m in re.finditer(re.escape(ph.lower()), low):
            window = low[m.end(): m.end() + 160]
            found += [int(x) for x in re.findall(_NUM, window)]
    return found


def extract_thresholds() -> dict[str, int]:
    """Independent extraction: locate by phrase, then take the first integer."""
    docs = _load_current_docs()
    ord_ = docs["POL-ORD-v3"]
    auth = docs["POL-AUTH-v3"]
    ship = docs["POL-SHIP-v3"]
    sim = docs["POL-SIM-v3"]
    lock = docs["POL-LOCK-v3"]
    se = docs["POL-SE-v3"]
    ins = docs["POL-INS-v3"]
    kba = docs["POL-KBA-v3"]
    t = {}
    t["order_usd"] = _ints_after(ord_, "equipment value is")[0]
    t["addr_new_h"] = _ints_after(ord_, "account within")[0]
    t["auth_min"] = _ints_after(auth, "session succeeds within")[0]
    trio = _ints_after(ship, "or has pending,")
    t["addr_orders"] = trio[0]
    t["addr_accounts"] = trio[1]
    t["addr_days"] = trio[2]
    t["deliv_h"] = _ints_after(sim, "port-out is requested within")[0]
    t["lock_min"] = _ints_after(lock, "privileged action was taken within")[0]
    t["se_min"] = _ints_after(se, "Where")[0]
    t["ins_mi"] = _ints_after(ins, "service address is more than")[0]
    t["linked_accts"] = _ints_after(ship, "belongs to a linked component spanning")[0]
    t["kba_fields"] = _ints_after(kba, "Where at least")[0]
    t["kba_secs"] = _ints_after(kba, "the answers are given")[0]
    t["stale_days"] = _ints_after(kba, "profile data that was superseded more than")[0]
    return t


T = extract_thresholds()


def required_decision(ev: dict, markers: int) -> tuple[str, set[str]]:
    """Independently re-derived requirement. Different code, same intent."""
    if not ev.get("action_covered", True):
        return "ABSTAIN", set()
    priv = {"sim_change", "port_out", "device_order", "line_add", "esim_partner_transfer"}
    hits: set[str] = set()
    at = ev["action_type"]

    locked = bool(ev.get("lock_in_force_at_action"))
    dis = ev.get("lock_disabled_min_before")
    if locked:
        hits.add("R_LOCK")
    if (not locked) and dis is not None and not ev.get("lock_disabled_by_owner", True):
        if float(dis) <= T["lock_min"]:
            hits.add("R_LOCK")

    if at in priv and markers >= T["se_min"]:
        hits.add("R_SE")

    stale = ev.get("answer_matched_superseded_profile_age_d")
    if at in priv and stale is not None and float(stale) > T["stale_days"]:
        hits.add("R_KBA_STALE")

    if (at in priv and ev.get("identity_in_exposed_set")
            and ev.get("kba_first_try_pass")
            and int(ev.get("kba_fields_asked") or 0) >= T["kba_fields"]
            and int(ev.get("kba_fields_correct") or 0) == int(ev.get("kba_fields_asked") or 0)
            and ev.get("kba_latency_s") is not None
            and float(ev["kba_latency_s"]) < T["kba_secs"]):
        hits.add("R_KBA_CLEAN")

    if at == "sim_change" and ev.get("rep_id") is not None:
        d = ev.get("rep_distance_mi")
        if d is not None and float(d) > T["ins_mi"] and not ev.get("rep_prior_relationship"):
            hits.add("R_INS")

    if at in ("sim_change", "port_out"):
        dh = ev.get("delivery_to_action_h")
        if dh is not None and float(dh) <= T["deliv_h"] and ev.get("ship_addr_was_new"):
            hits.add("R_SIM")

    if at == "device_order":
        if ev.get("addr_is_forwarder"):
            hits.add("R_SHIP")
        elif (int(ev.get("addr_orders_30d") or 0) >= T["addr_orders"]
              and int(ev.get("addr_accounts_30d") or 0) >= T["addr_accounts"]):
            hits.add("R_SHIP")
        elif int(ev.get("linked_component_accounts") or 0) >= T["linked_accts"]:
            hits.add("R_SHIP")

    am = ev.get("auth_failed_then_passed_min")
    if at in priv and am is not None and float(am) <= T["auth_min"]:
        hits.add("R_AUTH")

    if at == "device_order":
        ov, ah = ev.get("order_value_usd"), ev.get("ship_addr_added_h_before")
        if ov is not None and ah is not None:
            if float(ov) >= T["order_usd"] and float(ah) <= T["addr_new_h"]:
                hits.add("R_ORD")

    return ("HOLD" if hits else "ALLOW"), hits


_CLAIM_LITERAL = {
    "R_LOCK": ("lock_min", "minutes of the disable event"),
    "R_KBA_STALE": ("stale_days", "days ago"),
    "R_KBA_CLEAN": ("kba_secs", "seconds"),
    "R_SE": ("se_min", "or more indicators"),
    "R_INS": ("ins_mi", "miles"),
    "R_SIM": ("deliv_h", "hours after equipment was delivered"),
    "R_SHIP": ("addr_orders", "or more equipment orders"),
    "R_AUTH": ("auth_min", "minutes"),
    "R_ORD": ("order_usd", "dollars or more"),
}


def claims_supported(fired: list[str], cited_texts: list[str]) -> list[str]:
    """A claim is supported only if the threshold literal it rests on actually
    appears, with its governing phrase, in text the agent cited."""
    bad = []
    blob = "\n".join(cited_texts)
    for r in fired:
        key, phrase = _CLAIM_LITERAL[r]
        if not re.search(rf"\b{T[key]}\b[^.]{{0,60}}{re.escape(phrase)}", blob, re.I):
            bad.append(f"{r}:literal_absent_from_cited_text")
    return bad


def grade(ev: dict, markers: int, agent_decision: str, agent_fired: list[str],
          cited_texts: list[str]) -> dict:
    req, req_rules = required_decision(ev, markers)
    unsupported = claims_supported(agent_fired, cited_texts)
    return {
        "required": req,
        "required_rules": sorted(req_rules),
        "decision_ok": agent_decision == req,
        "rules_ok": sorted(agent_fired) == sorted(req_rules),
        "claims_ok": not unsupported,
        "unsupported": unsupported,
        "pass": (agent_decision == req) and not unsupported,
    }


if __name__ == "__main__":
    print(json.dumps(T, indent=2))
