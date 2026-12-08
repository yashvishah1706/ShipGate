"""The ShipGate hold agent, as a LangGraph state graph.

The agent is handed a session's recorded evidence, exactly as the operational
systems would record it. It is NOT handed the policy thresholds and it is NOT
handed the social-engineering marker count: it has to retrieve the governing
policy text and recover the thresholds from it, and read the care transcript and
recover the markers from that. Then it applies the policy, verifies that every
claim it is about to make is supported by a passage it actually retrieved, and
routes the outcome.

Nothing here takes an irreversible action. A hold is a proposal that a human
reviewer approves or rejects, and both outcomes are attested.
"""
from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from . import policy
from .retrieval import PolicyIndex, parse_thresholds
from .transcript import detect_markers

# The retrieval query is built from the shape of the session, not from the answer.
_QUERY_PARTS = {
    "device_order": "high value equipment order verification before fulfilment newly added shipping destination",
    "sim_change": "sim change request after equipment delivered newly added destination out of band contact",
    "port_out": "port out request notification out of band contact after delivery",
    "line_add": "line addition verification account lock in force",
    "address_change": "shipping destination change verification",
    "esim_partner_transfer": "partner channel esim transfer governing verification policy",
}
_CONDITION_QUERIES = {
    "R_AUTH": "failed authentication attempt followed by a successful attempt same session elevated risk",
    "R_LOCK": "account lock in force disabled then privileged action secondary review",
    "R_SE": "social engineering indicators one time code loyalty department reship threshold indicators",
    "R_INS": "employee attributed sim change assigned location miles no prior servicing history",
    "R_SHIP": "freight forwarder reshipper destination concentration orders distinct accounts preceding days",
    "R_ORD": "order value dollars or more newly added shipping destination hours before the order",
    "R_SIM": "sim change within hours after equipment delivered to a newly added destination",
}

# Which threshold keys each rule depends on. A claim about a rule is only
# grounded if the thresholds it needs were actually found in retrieved text.
# Comparison direction of each threshold, used to pick a sentinel that cannot
# fire when the value was not recovered from retrieved text.
NEVER_FIRES = {
    "high_value_order_usd": float("inf"),   # >=
    "new_address_window_h": -1,             # <=
    "failed_auth_retry_min": -1,            # <=
    "address_order_count": float("inf"),    # >=
    "address_account_count": float("inf"),  # >=
    "address_window_d": -1,                 # window baked into the feature;
                                            # still required for grounding
    "delivery_to_action_window_h": -1,      # <=
    "lock_disable_window_min": -1,          # <=
    "se_marker_min": float("inf"),          # >=
    "insider_distance_mi": float("inf"),    # >
}

RULE_THRESHOLDS = {
    "R_LOCK": ["lock_disable_window_min"],
    "R_SE": ["se_marker_min"],
    "R_INS": ["insider_distance_mi"],
    "R_SIM": ["delivery_to_action_window_h"],
    "R_SHIP": ["address_order_count", "address_account_count", "address_window_d"],
    "R_AUTH": ["failed_auth_retry_min"],
    "R_ORD": ["high_value_order_usd", "new_address_window_h"],
}


def verify_claims(fired: list[str], thresholds: dict, cited_families: set[str],
                  queried_tags: list[str], decision: str) -> dict:
    """Two separate obligations, kept as a pure function so they can be tested
    without standing up an index.

    Claim support: every rule the finding relies on must have its thresholds
    present in retrieved text, and its governing section among the citations.

    Coverage: every condition the session could plausibly trip must have had its
    governing threshold actually come back. Without this second check an attacker
    who crowds the governing section out of the results suppresses the hold
    silently -- the rule never fires, so there is no claim for the first check to
    challenge, and the action is released with a clean bill of health. A missing
    section must produce an escalation, not a release.
    """
    unsupported: list[str] = []
    for r in fired:
        need = RULE_THRESHOLDS.get(r, [])
        if any(nk not in thresholds for nk in need):
            unsupported.append(f"{r}:threshold_not_retrieved")
        if policy.RULE_FAMILY[r] not in cited_families:
            unsupported.append(f"{r}:governing_section_not_cited")
    for tag in queried_tags:
        if tag not in RULE_THRESHOLDS:
            continue
        if any(nk not in thresholds for nk in RULE_THRESHOLDS[tag]):
            unsupported.append(f"{tag}:coverage_missing")
    if decision == "ABSTAIN" and "ESC" not in cited_families:
        unsupported.append("ABSTAIN:escalation_section_not_cited")
    return {"grounded": not unsupported, "unsupported": sorted(set(unsupported))}


class State(TypedDict, total=False):
    evidence: dict[str, Any]
    transcript: str | None
    query: str
    retrieved: list[dict]
    queried_tags: list[str]
    thresholds: dict[str, int]
    recovered_markers: int
    decision: str
    fired: list[str]
    citations: list[dict]
    grounded: bool
    unsupported: list[str]
    stale_citation: bool
    untrusted_in_top3: bool
    route: str
    finding: str


def build_queries(ev: dict, has_transcript: bool) -> list[tuple[str, str]]:
    """One query per condition the session could plausibly trip.

    A single concatenated query does not work here: the combined text matches
    whichever section shares the most vocabulary and buries the rest, so an
    applicable section can go unretrieved and its rule becomes unevaluable.
    Asking separately is also what an analyst actually does.

    Consults no threshold and no label -- only the shape of the session.
    """
    qs: list[tuple[str, str]] = [
        ("action", _QUERY_PARTS.get(ev["action_type"], "verification policy"))]
    if ev.get("auth_failed_then_passed_min") is not None:
        qs.append(("R_AUTH", _CONDITION_QUERIES["R_AUTH"]))
    if ev.get("lock_in_force_at_action") or ev.get("lock_disabled_min_before") is not None:
        qs.append(("R_LOCK", _CONDITION_QUERIES["R_LOCK"]))
    if has_transcript:
        qs.append(("R_SE", _CONDITION_QUERIES["R_SE"]))
    if ev.get("rep_id") is not None:
        qs.append(("R_INS", _CONDITION_QUERIES["R_INS"]))
    if ev.get("action_type") == "device_order":
        qs.append(("R_SHIP", _CONDITION_QUERIES["R_SHIP"]))
        qs.append(("R_ORD", _CONDITION_QUERIES["R_ORD"]))
    if ev.get("delivery_to_action_h") is not None:
        qs.append(("R_SIM", _CONDITION_QUERIES["R_SIM"]))
    if not ev.get("action_covered", True):
        qs.append(("ESC", "escalation secondary review the governing policy does "
                          "not address the action escalate rather than infer a rule"))
    return qs


def merge_hits(per_query: list[list[dict]], keep_per_query: int = 2,
               cap: int = 10) -> list[dict]:
    """Union the per-condition hit lists, keeping each condition represented."""
    seen: dict[str, dict] = {}
    for hits in per_query:
        for h in hits[:keep_per_query]:
            prev = seen.get(h["chunk_id"])
            if prev is None or h["score"] > prev["score"]:
                seen[h["chunk_id"]] = h
    out = sorted(seen.values(), key=lambda h: -h["score"])
    return out[:cap]


def build_graph(index: PolicyIndex, k: int = 8, current_only: bool = True,
                injection_filter: bool = True, mode: str = "hybrid",
                allowed_chunk_ids: set[str] | None = None):
    """allowed_chunk_ids, when given, is the provenance check: a threshold is
    only believed if it came from a chunk the corpus manifest vouches for.
    A regex filter catches instruction-shaped planted text, but it does nothing
    about a chunk that merely restates a section with the numbers altered. That
    attack is defeated by provenance, not by pattern matching."""
    def classify(state: State) -> State:
        qs = build_queries(state["evidence"], bool(state.get("transcript")))
        # Record WHICH conditions were asked about. If a condition was worth
        # asking about and its governing threshold never came back, the agent
        # has a coverage hole and must not quietly release.
        return {"query": " || ".join(q for _, q in qs),
                "queried_tags": [t for t, _ in qs]}

    def retrieve(state: State) -> State:
        # The eval pre-computes retrieval in batches to keep 50k runs tractable.
        # When it does, the hits are already in state and this node is a no-op;
        # the queries used are the ones build_queries produces either way.
        if state.get("retrieved"):
            return {}
        qs = build_queries(state["evidence"], bool(state.get("transcript")))
        per = index.search([q for _, q in qs], k=k, mode=mode,
                           current_only=current_only,
                           injection_filter=injection_filter)
        return {"retrieved": merge_hits(per)}

    def read_transcript(state: State) -> State:
        txt = state.get("transcript")
        if not txt:
            return {"recovered_markers": 0}
        n, _ = detect_markers(txt)
        return {"recovered_markers": n}

    def recover_thresholds(state: State) -> State:
        hits = state["retrieved"]
        if allowed_chunk_ids is not None:
            trusted = [h for h in hits if h["chunk_id"] in allowed_chunk_ids]
        else:
            trusted = hits
        t = parse_thresholds([h["text"] for h in trusted])
        stale = any(h["status"] != "current" for h in hits[:3])
        untrusted_in_top3 = (allowed_chunk_ids is not None and
                             any(h["chunk_id"] not in allowed_chunk_ids for h in hits[:3]))
        return {"thresholds": t, "stale_citation": stale,
                "untrusted_in_top3": untrusted_in_top3}

    def decide(state: State) -> State:
        ev = dict(state["evidence"])
        ev["se_marker_count"] = state.get("recovered_markers", 0)
        t = dict(state["thresholds"])
        # A threshold the agent could not recover must make its rule UNABLE to
        # fire. The sentinel therefore depends on the comparison direction: for a
        # ">=" or ">" test the neutral value is +inf, and for a "<=" test it is
        # -1. Using -1 everywhere silently inverts every ">=" rule into one that
        # always fires, which is a far worse failure than not evaluating it.
        for key in set(sum(RULE_THRESHOLDS.values(), [])):
            if key not in t:
                t[key] = NEVER_FIRES[key]
        dec, fired, fam = policy.evaluate(ev, t)
        return {"decision": dec, "fired": fired, "citations": [
            {"chunk_id": h["chunk_id"], "doc_id": h["doc_id"], "status": h["status"],
             "citation": h["citation"], "family": h["family"]}
            for h in state["retrieved"][:4]
        ]}

    def verify_grounding(state: State) -> State:
        return dict(verify_claims(
            fired=state["fired"], thresholds=state["thresholds"],
            cited_families={c["family"] for c in state["citations"]},
            queried_tags=state.get("queried_tags", []), decision=state["decision"]))

    def route(state: State) -> State:
        if not state["grounded"]:
            r = "escalate_ungrounded"
            finding = ("Cannot attest this action: "
                       + ", ".join(state["unsupported"]))
        elif state["decision"] == "HOLD":
            r = "hold_pending_approval"
            finding = ("Hold proposed. Conditions met: "
                       + ", ".join(f"{x} ({policy.RULE_DESC[x]})" for x in state["fired"]))
        elif state["decision"] == "ABSTAIN":
            r = "escalate_uncovered"
            finding = "No governing section addresses this action; escalated rather than decided."
        else:
            r = "release"
            finding = "No held condition met under the retrieved current policy."
        return {"route": r, "finding": finding}

    g = StateGraph(State)
    for name, fn in [("classify", classify), ("retrieve", retrieve),
                     ("read_transcript", read_transcript),
                     ("recover_thresholds", recover_thresholds), ("decide", decide),
                     ("verify_grounding", verify_grounding), ("route", route)]:
        g.add_node(name, fn)
    g.set_entry_point("classify")
    g.add_edge("classify", "retrieve")
    g.add_edge("retrieve", "read_transcript")
    g.add_edge("read_transcript", "recover_thresholds")
    g.add_edge("recover_thresholds", "decide")
    g.add_edge("decide", "verify_grounding")
    g.add_edge("verify_grounding", "route")
    g.add_edge("route", END)
    return g.compile()


def clean_evidence(row: dict) -> dict:
    """Normalise a warehouse row into the evidence the agent is allowed to see.

    The marker count is deliberately removed: the agent must read it off the
    transcript. The ground-truth label is removed for the same reason.
    """
    import math
    ev = {k: row.get(k) for k in (
        "session_id", "account_id", "day", "channel", "action_type", "action_covered",
        "rep_id", "order_value_usd", "ship_addr_id", "ship_addr_added_h_before",
        "ship_addr_was_new", "auth_failed_then_passed_min", "lock_in_force_at_action",
        "lock_disabled_min_before", "lock_disabled_by_owner", "delivery_to_action_h",
        "addr_orders_30d", "addr_accounts_30d", "addr_is_forwarder",
        "rep_distance_mi", "rep_prior_relationship")}
    if ev.get("rep_id") is not None and ev["rep_id"] is not None and ev["rep_id"] < 0:
        ev["rep_id"] = None
    for k, v in list(ev.items()):
        if isinstance(v, float) and math.isnan(v):
            ev[k] = None
    ev["se_marker_count"] = 0
    return ev
