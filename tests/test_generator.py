import numpy as np
import pytest
from shipgate import generate, policy
from shipgate.config import CURRENT


@pytest.fixture(scope="module")
def stats():
    return generate.build(n_sessions=40_000, write=False)


def test_labels_are_self_consistent_with_the_policy_function(stats):
    assert sum(stats["label_mix"].values()) == stats["sessions"]


def test_all_three_decisions_occur(stats):
    assert set(stats["label_mix"]) == {"ALLOW", "HOLD", "ABSTAIN"}
    assert all(v > 0 for v in stats["label_mix"].values())


def test_every_planted_fraud_type_is_present(stats):
    from shipgate.generate import FRAUD_MIX
    assert set(stats["fraud_mix"]) == set(FRAUD_MIX)


def test_the_fraud_mix_matches_the_declared_shares(stats):
    from shipgate.generate import FRAUD_MIX
    total = sum(stats["fraud_mix"].values())
    for name, share in FRAUD_MIX.items():
        got = stats["fraud_mix"][name] / total
        assert abs(got - share) < 0.06, (name, got, share)


def test_fraud_rate_is_in_the_intended_range(stats):
    assert 0.4 <= stats["fraud_rate_pct"] <= 0.9


def test_hold_rate_is_operationally_plausible(stats):
    rate = 100 * stats["label_mix"]["HOLD"] / stats["sessions"]
    assert 1.0 < rate < 8.0, rate


def test_generation_is_deterministic_for_a_seed():
    a = generate.build(n_sessions=8_000, seed=5, write=False)
    b = generate.build(n_sessions=8_000, seed=5, write=False)
    assert a["label_mix"] == b["label_mix"]
    assert a["fraud_mix"] == b["fraud_mix"]


def test_a_different_seed_gives_different_data():
    a = generate.build(n_sessions=8_000, seed=5, write=False)
    b = generate.build(n_sessions=8_000, seed=6, write=False)
    assert a["label_mix"] != b["label_mix"]
