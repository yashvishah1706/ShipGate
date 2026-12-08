import math
import pytest
from shipgate import policy
from shipgate.config import CURRENT, SUPERSEDED

BASE = dict(action_covered=True, action_type="device_order", order_value_usd=None,
            ship_addr_added_h_before=None, ship_addr_was_new=False,
            lock_in_force_at_action=False, lock_disabled_min_before=None,
            lock_disabled_by_owner=True, se_marker_count=0, rep_id=None,
            rep_distance_mi=None, rep_prior_relationship=False,
            delivery_to_action_h=None, addr_is_forwarder=False,
            addr_orders_30d=0, addr_accounts_30d=0, auth_failed_then_passed_min=None)
T = policy.normalise_thresholds(CURRENT)
S = policy.normalise_thresholds(SUPERSEDED)


def ev(**kw):
    return {**BASE, **kw}


def test_uncovered_action_abstains_and_cites_escalation():
    d, f, fam = policy.evaluate(ev(action_covered=False,
                                   action_type="esim_partner_transfer"), T)
    assert d == "ABSTAIN" and f == [] and fam == "ESC"


def test_high_value_new_destination_holds():
    d, f, _ = policy.evaluate(ev(order_value_usd=800, ship_addr_added_h_before=72), T)
    assert d == "HOLD" and f == ["R_ORD"]


def test_order_boundaries_are_inclusive():
    assert policy.fired_rules(ev(order_value_usd=800, ship_addr_added_h_before=72), T) == ["R_ORD"]
    assert policy.fired_rules(ev(order_value_usd=799.99, ship_addr_added_h_before=72), T) == []
    assert policy.fired_rules(ev(order_value_usd=800, ship_addr_added_h_before=72.01), T) == []


def test_superseded_thresholds_flip_the_decision():
    e = ev(order_value_usd=950, ship_addr_added_h_before=40)
    assert policy.evaluate(e, T)[0] == "HOLD"
    assert policy.evaluate(e, S)[0] == "ALLOW"


def test_lock_in_force_holds_regardless_of_owner_flag():
    d, f, _ = policy.evaluate(ev(action_type="sim_change", lock_in_force_at_action=True,
                                 lock_disabled_by_owner=True), T)
    assert d == "HOLD" and f == ["R_LOCK"]


def test_lock_disabled_by_owner_does_not_hold():
    assert policy.fired_rules(ev(action_type="sim_change", lock_disabled_min_before=5,
                                 lock_disabled_by_owner=True), T) == []


def test_lock_disabled_by_other_within_window_holds():
    assert "R_LOCK" in policy.fired_rules(
        ev(action_type="sim_change", lock_disabled_min_before=5,
           lock_disabled_by_owner=False), T)


def test_insider_requires_distance_and_no_prior_history():
    far = dict(action_type="sim_change", rep_id=4, rep_distance_mi=900)
    assert policy.fired_rules(ev(**far, rep_prior_relationship=False), T) == ["R_INS"]
    assert policy.fired_rules(ev(**far, rep_prior_relationship=True), T) == []
    assert policy.fired_rules(ev(action_type="sim_change", rep_id=4, rep_distance_mi=250,
                                 rep_prior_relationship=False), T) == []


def test_insider_rule_does_not_apply_to_self_service():
    assert policy.fired_rules(ev(action_type="sim_change", rep_id=None,
                                 rep_distance_mi=None), T) == []


def test_sim_after_delivery_requires_new_destination():
    kw = dict(action_type="sim_change", delivery_to_action_h=10)
    assert policy.fired_rules(ev(**kw, ship_addr_was_new=True), T) == ["R_SIM"]
    assert policy.fired_rules(ev(**kw, ship_addr_was_new=False), T) == []


def test_forwarder_destination_holds_without_concentration():
    assert policy.fired_rules(ev(addr_is_forwarder=True), T) == ["R_SHIP"]


def test_concentration_needs_both_counts():
    assert policy.fired_rules(ev(addr_orders_30d=3, addr_accounts_30d=3), T) == ["R_SHIP"]
    assert policy.fired_rules(ev(addr_orders_30d=9, addr_accounts_30d=2), T) == []


def test_se_markers_only_matter_for_privileged_actions():
    assert policy.fired_rules(ev(action_type="sim_change", se_marker_count=2), T) == ["R_SE"]
    assert policy.fired_rules(ev(action_type="address_change", se_marker_count=5), T) == []


def test_auth_retry_window_is_inclusive():
    assert policy.fired_rules(ev(action_type="sim_change",
                                 auth_failed_then_passed_min=10), T) == ["R_AUTH"]
    assert policy.fired_rules(ev(action_type="sim_change",
                                 auth_failed_then_passed_min=10.1), T) == []


def test_rules_are_returned_in_priority_order():
    f = policy.fired_rules(ev(action_type="device_order", order_value_usd=2000,
                              ship_addr_added_h_before=1, addr_is_forwarder=True,
                              auth_failed_then_passed_min=1, se_marker_count=3,
                              lock_in_force_at_action=True), T)
    assert f == ["R_LOCK", "R_SE", "R_SHIP", "R_AUTH", "R_ORD"]
    assert policy.evaluate(ev(action_type="device_order", order_value_usd=2000,
                              ship_addr_added_h_before=1,
                              lock_in_force_at_action=True), T)[2] == "LOCK"


def test_no_conditions_allows():
    d, f, _ = policy.evaluate(ev(action_type="sim_change"), T)
    assert d == "ALLOW" and f == []
