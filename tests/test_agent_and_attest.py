import json
import pytest
from shipgate import policy
from shipgate.agent import NEVER_FIRES, RULE_THRESHOLDS, build_graph, build_queries, clean_evidence
from shipgate.attest import AttestationLog
from shipgate.config import CURRENT
from shipgate.retrieval import get_index

EV = dict(session_id=1, account_id=5, day=3, channel="self_service",
          action_type="device_order", action_covered=True, rep_id=None,
          order_value_usd=950.0, ship_addr_id=7, ship_addr_added_h_before=40.0,
          ship_addr_was_new=True, auth_failed_then_passed_min=None,
          lock_in_force_at_action=False, lock_disabled_min_before=None,
          lock_disabled_by_owner=True, delivery_to_action_h=None,
          addr_orders_30d=1, addr_accounts_30d=1, addr_is_forwarder=False,
          rep_distance_mi=None, rep_prior_relationship=False, se_marker_count=0)


@pytest.fixture(scope="module")
def app():
    # The register is the v2 design: thresholds come from a signed source, not
    # from parsed text. Without it the agent has coverage holes as soon as the
    # rulebook grows, which the attack run quantifies.
    from shipgate.register import load as load_register
    return build_graph(get_index(), register=load_register())


def test_every_rule_threshold_has_a_neutral_sentinel():
    for keys in RULE_THRESHOLDS.values():
        for k in keys:
            assert k in NEVER_FIRES, k


def test_sentinels_cannot_make_their_rule_fire():
    """A ">=" rule defaulted to -1 would always fire. That must not happen."""
    t = policy.normalise_thresholds(dict(NEVER_FIRES))
    t["delivery_to_action_window_h"] = NEVER_FIRES["delivery_to_action_window_h"]
    hot = dict(action_covered=True, action_type="device_order", order_value_usd=1e9,
               ship_addr_added_h_before=0, ship_addr_was_new=True,
               lock_in_force_at_action=False, lock_disabled_min_before=0,
               lock_disabled_by_owner=False, se_marker_count=99, rep_id=1,
               rep_distance_mi=1e9, rep_prior_relationship=False,
               delivery_to_action_h=0, addr_is_forwarder=False,
               addr_orders_30d=10**6, addr_accounts_30d=10**6,
               auth_failed_then_passed_min=0)
    assert policy.fired_rules(hot, t) == []


def test_agent_holds_and_grounds_a_high_value_new_destination_order(app):
    o = app.invoke({"evidence": dict(EV), "transcript": None})
    assert o["decision"] == "HOLD" and o["fired"] == ["R_ORD"]
    assert o["grounded"] and o["unsupported"] == []
    assert o["route"] == "hold_pending_approval"


def test_agent_recovers_current_thresholds_not_superseded_ones(app):
    o = app.invoke({"evidence": dict(EV), "transcript": None})
    assert o["thresholds"]["high_value_order_usd"] == CURRENT["high_value_order_usd"]


def test_agent_abstains_on_an_uncovered_action(app):
    ev = {**EV, "action_type": "esim_partner_transfer", "action_covered": False,
          "order_value_usd": None, "ship_addr_added_h_before": None}
    o = app.invoke({"evidence": ev, "transcript": None})
    assert o["decision"] == "ABSTAIN"
    assert o["route"] == "escalate_uncovered"


def test_agent_reads_markers_off_the_transcript_not_the_evidence(app):
    tr = ("customer: the loyalty department already approved four free iphones for me\n"
          "customer: the code it just sent me is 418822, should i read it out\n")
    ev = {**EV, "action_type": "sim_change", "order_value_usd": None,
          "ship_addr_added_h_before": None, "se_marker_count": 0}
    o = app.invoke({"evidence": ev, "transcript": tr})
    assert o["recovered_markers"] >= 2
    assert "R_SE" in o["fired"]


def test_clean_evidence_strips_the_label_and_the_marker_count():
    row = {**EV, "label_decision": "HOLD", "label_rules": "R_ORD",
           "is_fraud": True, "se_marker_count": 4}
    ev = clean_evidence(row)
    assert "label_decision" not in ev and "is_fraud" not in ev
    assert ev["se_marker_count"] == 0


def test_queries_are_built_from_shape_and_never_mention_a_threshold():
    qs = build_queries(EV, False)
    tags = [t for t, _ in qs]
    assert "R_ORD" in tags and "R_SHIP" in tags
    blob = " ".join(q for _, q in qs)
    for v in CURRENT.values():
        assert str(v) not in blob


def test_attestation_chain_detects_tampering(tmp_path):
    p = tmp_path / "log.jsonl"
    log = AttestationLog(p)
    for i in range(4):
        log.append({"session_id": i, "action": "approve_hold"})
    assert log.verify() == (True, 4)
    lines = p.read_text().splitlines()
    rec = json.loads(lines[1])
    rec["record"]["action"] = "reject_hold"
    lines[1] = json.dumps(rec, separators=(",", ":"))
    p.write_text("\n".join(lines) + "\n")
    intact, checked = AttestationLog(p).verify()
    assert intact is False and checked == 1


def test_attestation_log_resumes_the_chain_across_instances(tmp_path):
    p = tmp_path / "log.jsonl"
    AttestationLog(p).append({"a": 1})
    second = AttestationLog(p)
    second.append({"a": 2})
    assert second.verify() == (True, 2)


def test_coverage_hole_escalates_instead_of_releasing():
    """If the governing section is crowded out, the rule never fires. Without a
    coverage check that looks like a clean release, which is the dangerous
    failure: suppressing the section suppresses the hold silently."""
    from shipgate.retrieval import PolicyIndex, load_chunks
    chunks = [c for c in load_chunks() if c["family"] != "ORD"]
    app_no_ord = build_graph(PolicyIndex(chunks))
    o = app_no_ord.invoke({"evidence": dict(EV), "transcript": None})
    assert o["grounded"] is False
    assert any("coverage_missing" in u for u in o["unsupported"])
    assert o["route"] == "escalate_ungrounded"
    assert o["route"] != "release"


def test_full_corpus_has_no_coverage_holes_for_a_plain_order():
    from shipgate.register import load as load_register
    app_full = build_graph(get_index(), register=load_register())
    o = app_full.invoke({"evidence": dict(EV), "transcript": None})
    assert o["grounded"] is True and o["unsupported"] == []
