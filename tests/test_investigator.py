import json
import os

import pytest

os.environ.setdefault("SHIPGATE_LOG", "/tmp/test_inv_attest.jsonl")
from shipgate import investigator as I  # noqa: E402


@pytest.fixture(scope="module")
def hold_account():
    d = I.data()
    return int(d.con.execute("SELECT account_id FROM sessions WHERE label_decision='HOLD' "
                             "AND action_type='device_order' ORDER BY session_id LIMIT 1").fetchall()[0][0])


def test_no_tool_returns_ground_truth(hold_account):
    sid = json.loads(I.get_recent_actions.invoke({"account_id": hold_account}))[0]["session_id"]
    outs = [I.get_account.invoke({"account_id": hold_account}),
            I.get_recent_actions.invoke({"account_id": hold_account}),
            I.get_account_events.invoke({"account_id": hold_account}),
            I.get_linked_accounts.invoke({"account_id": hold_account}),
            I.evaluate_action.invoke({"session_id": sid})]
    for o in outs:
        for h in I.HIDDEN:
            assert f'"{h}"' not in o, h


def test_hold_waits_for_a_human_and_decline_places_nothing(hold_account):
    inv = I.Investigator()
    before = len(I._HOLDS)
    r = inv.start(hold_account)
    assert r["awaiting_approval"] and r["proposed_hold"]
    assert len(I._HOLDS) == before            # paused: nothing held yet
    r = inv.resume(r["thread_id"], False, "tester")
    assert len(I._HOLDS) == before            # declined: still nothing held
    assert "declined" in r["summary"]


def test_approved_hold_is_recorded(hold_account):
    inv = I.Investigator()
    r = inv.start(hold_account)
    before = len(I._HOLDS)
    r = inv.resume(r["thread_id"], True, "tester")
    assert len(I._HOLDS) == before + 1
    assert I._HOLDS[-1]["approved_by"] == "tester"
    assert r["claims_unsupported"] == []


def test_grounding_check_catches_fabricated_claims():
    tools = ['{"session_id": 183362, "decision": "HOLD", "fired": ["R_SHIP"], "citations": ["POL-SHIP-v3"]}']
    n, bad = I.check_claims("Session #183362 HOLD under R_SHIP citing POL-SHIP-v3.", tools)
    assert n == 3 and bad == []
    n, bad = I.check_claims("Session #183362 HOLD under R_SIM citing POL-LOCK-v3; 14 linked accounts.", tools)
    assert set(bad) == {"R_SIM", "POL-LOCK-v3", "14"}


def test_data_layer_strips_labels_even_from_select_star():
    """Defence in depth: a future tool that selects every column still gets no labels."""
    row = I.data().q("SELECT * FROM sessions LIMIT 1")[0]
    assert not (set(row) & I.HIDDEN)
    assert "session_id" in row


def test_tools_survive_parallel_calls():
    """Claude asks for several lookups at once; one shared DuckDB connection
    used to refuse the second ("connection is busy"). Each query now has its own cursor."""
    from concurrent.futures import ThreadPoolExecutor
    from shipgate import investigator as I
    calls = [lambda: I.get_account.invoke({"account_id": 274314}),
             lambda: I.get_recent_actions.invoke({"account_id": 274314}),
             lambda: I.get_account_events.invoke({"account_id": 274314}),
             lambda: I.get_linked_accounts.invoke({"account_id": 274314})] * 6
    with ThreadPoolExecutor(8) as ex:
        out = list(ex.map(lambda f: f(), calls))
    assert len(out) == 24 and all(isinstance(o, str) and o for o in out)
