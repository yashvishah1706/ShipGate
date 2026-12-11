"""Which real regulation each ShipGate rule rests on, and what the law requires
the carrier to do for each kind of action.

The map was written by reading the paragraphs (FCC 23-95, 47 CFR 64.2010 and
52.37 as in force from 2026-11-18). Every citation is checked against the
parsed corpus by a test, so a typo or a renumbering fails loudly. Two rules have
no federal rule behind them and say so: reshipping concentration and high-value
orders to a new address are retail-fraud controls, not SIM-swap regulation.

The numeric thresholds in ShipGate's policy are the carrier's own choices. The
FCC sets baselines, not numbers (FCC 23-95 ¶20-¶22); nothing here claims a
threshold comes from the FCC.
"""
from __future__ import annotations

from .regsearch import best_sentence, corpus

RULE_BASIS = {
    "R_LOCK": {"cites": ["47 CFR 64.2010(h)(4)", "47 CFR 52.37(d)", "FCC 23-95 ¶41", "FCC 23-95 ¶61"],
               "why": "With a lock on, the carrier may not process a SIM change or port-out until the customer removes it."},
    "R_KBA_STALE": {"cites": ["47 CFR 64.2010(h)(1)", "FCC 23-95 ¶29"],
                    "why": "Authentication must not rely on readily available biographical or account information, which is not secure."},
    "R_KBA_CLEAN": {"cites": ["47 CFR 64.2010(h)(1)", "FCC 23-95 ¶29"],
                    "why": "Authentication must not rely on readily available biographical information: a perfect pass proves little when the answers are in breached data."},
    "R_AUTH": {"cites": ["47 CFR 64.2010(h)(2)", "FCC 23-95 ¶31"],
               "why": "Carriers must have procedures for failed authentication attempts on SIM change requests."},
    "R_SE": {"cites": ["47 CFR 64.2010(h)(7)", "FCC 23-95 ¶69", "FCC 23-95 ¶71"],
             "why": "Employees must be trained to identify fraudulent SIM change requests and route them to specialists."},
    "R_INS": {"cites": ["47 CFR 64.2010(h)(1)", "FCC 23-95 ¶50"],
              "why": "Employees handling inbound contacts must not reach account data before the customer is authenticated."},
    "R_SIM": {"cites": ["47 CFR 64.2010(h)(1)", "47 CFR 64.2010(h)(3)", "FCC 23-95 ¶35"],
              "why": "SIM changes need secure authentication and an immediate notice to the customer before they take effect."},
    "R_SHIP": {"cites": [], "why": "Internal retail-fraud control: no federal SIM-swap rule covers reshipping addresses."},
    "R_ORD": {"cites": [], "why": "Internal retail-fraud control: no federal SIM-swap rule covers order value or new addresses."},
}

# What the law requires for an action, whatever ShipGate decides.
OBLIGATIONS = {
    "sim_change": [("47 CFR 64.2010(h)(3)", "Notify the customer immediately, before the SIM change takes effect."),
                   ("47 CFR 64.2010(h)(8)", "Record the request, its outcome and the authentication used; keep 3 years.")],
    "esim_partner_transfer": [("47 CFR 64.2010(h)(3)", "Notify the customer immediately, before the SIM change takes effect."),
                              ("47 CFR 64.2010(h)(8)", "Record the request, its outcome and the authentication used; keep 3 years.")],
    "port_out": [("47 CFR 52.37(c)", "Notify the customer immediately of the port-out request.")],
    "address_change": [("47 CFR 64.2010(f)", "Notify the customer immediately when the address of record changes.")],
}


def _current(citation: str) -> dict | None:
    for c in corpus():
        if c["citation"] == citation and c["status"] == "current":
            return c
    return None


def basis_for(fired: list[str], action_type: str | None, query: str = "") -> dict:
    rules = []
    for r in fired:
        b = RULE_BASIS.get(r)
        if not b:
            continue
        refs = []
        for cite in b["cites"]:
            c = _current(cite)
            if c:
                refs.append({"citation": cite, "quote": best_sentence(b["why"], c["text"]),
                             "source": c["source"]})
        rules.append({"rule": r, "why": b["why"], "references": refs, "federal_rule": bool(b["cites"])})
    obligations = [{"citation": c, "requirement": t} for c, t in OBLIGATIONS.get(action_type or "", [])]
    return {"rules": rules, "obligations": obligations,
            "compliance_dates": {"47 CFR 64.2010(h)": "2026-12-17", "47 CFR 52.37": "2026-12-18"}}


def missing_citations() -> list[str]:
    """Citations in the map that are not in the current corpus (tested)."""
    bad = [c for b in RULE_BASIS.values() for c in b["cites"] if not _current(c)]
    bad += [c for obs in OBLIGATIONS.values() for c, _ in obs if not _current(c)]
    return bad
