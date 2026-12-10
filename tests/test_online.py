"""Online layer against a real Redis (SHIPGATE_REDIS_URL, default localhost:6380).

Skipped, not faked, when no Redis is reachable.
"""
import json
import uuid

import pytest
import redis

from shipgate.online.featurestore import FeatureStore


@pytest.fixture
def fs():
    try:
        f = FeatureStore(namespace="t" + uuid.uuid4().hex[:8])
        f.r.ping()
    except redis.exceptions.ConnectionError:
        pytest.skip("no Redis")
    yield f
    f.flush()


def test_window_is_strictly_before_and_thirty_days_back(fs):
    #               session, account, address, day, minute
    assert fs.observe_order(1, 10, 5, 40, 100)["addr_orders_30d"] == 0
    assert fs.observe_order(2, 11, 5, 41, 50) == {"addr_orders_30d": 1, "addr_accounts_30d": 1, "replayed": False}
    # day 71: the window starts at day 41, so session 1 (day 40) has aged out
    assert fs.observe_order(3, 10, 5, 71, 99)["addr_orders_30d"] == 1
    # same minute as the next order: not counted by it
    fs.observe_order(4, 12, 5, 71, 101)
    r = fs.observe_order(5, 13, 5, 71, 101)
    assert (r["addr_orders_30d"], r["addr_accounts_30d"]) == (2, 2)


def test_distinct_accounts_not_orders(fs):
    for s in range(1, 5):
        fs.observe_order(s, 99, 7, 10, s)          # one account, four orders
    r = fs.observe_order(9, 100, 7, 10, 30)
    assert (r["addr_orders_30d"], r["addr_accounts_30d"]) == (4, 1)


def test_replay_is_idempotent_and_does_not_double_count(fs):
    a = fs.observe_order(1, 10, 5, 40, 100)
    fs.observe_order(2, 11, 5, 40, 200)
    again = fs.observe_order(1, 10, 5, 40, 100)      # redelivered after a crash
    assert again["replayed"] and again["addr_orders_30d"] == a["addr_orders_30d"]
    assert fs.observe_order(3, 12, 5, 40, 300)["addr_orders_30d"] == 2   # not 3


def test_decision_is_remembered_once(fs):
    assert fs.remember_decision("k1", json.dumps({"decision": "HOLD"}))
    assert not fs.remember_decision("k1", json.dumps({"decision": "ALLOW"}))
    assert json.loads(fs.decision_for("k1"))["decision"] == "HOLD"


def test_materialised_component_size(fs):
    fs.load_components([1, 2], [12, 1])
    assert fs.account_features(1)["linked_component_accounts"] == 12
    assert fs.account_features(3)["linked_component_accounts"] == 0


def test_service_never_trusts_caller_supplied_online_features(fs):
    from shipgate.online.service import DecisionService

    class Agent:
        def invoke(self, st):
            self.seen = st["evidence"]
            return {"decision": "ALLOW", "fired": [], "citations": [], "grounded": True,
                    "threshold_source": "register"}

    svc = DecisionService.__new__(DecisionService)
    svc.fs, svc.agent, svc.n, svc.holds = fs, Agent(), 0, 0
    fs.load_components([7], [3])
    a = {"idempotency_key": "x", "session_id": 1, "account_id": 7, "action_type": "device_order",
         "evidence": {"action_type": "device_order", "addr_orders_30d": 999,
                      "linked_component_accounts": 999},
         "order": {"ship_addr_id": 5, "day": 10, "minute_of_day": 1}}
    d = svc.decide(a)
    assert svc.agent.seen["addr_orders_30d"] == 0
    assert svc.agent.seen["linked_component_accounts"] == 3
    assert not d["replayed"]
    assert svc.decide(a)["replayed"]                 # second delivery answered from Redis


def test_service_drops_caller_features_even_without_an_order(fs):
    """A SIM change carrying a forged addr_orders_30d must not reach the agent."""
    from shipgate.online.service import DecisionService

    class Agent:
        def invoke(self, st):
            self.seen = st["evidence"]
            return {"decision": "ALLOW", "fired": [], "citations": [], "grounded": True,
                    "threshold_source": "register"}

    svc = DecisionService.__new__(DecisionService)
    svc.fs, svc.agent, svc.n, svc.holds = fs, Agent(), 0, 0
    svc.decide({"idempotency_key": "y", "session_id": 2, "account_id": 8, "action_type": "sim_change",
                "evidence": {"action_type": "sim_change", "addr_orders_30d": 999, "addr_accounts_30d": 999}})
    assert "addr_orders_30d" not in svc.agent.seen
    assert "addr_accounts_30d" not in svc.agent.seen
