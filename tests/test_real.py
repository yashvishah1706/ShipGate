"""Real-data layer: the parsed regulations, the rule-to-law map, and the API."""
import pytest
from fastapi.testclient import TestClient

from shipgate.real.regbasis import RULE_BASIS, basis_for, missing_citations
from shipgate.real.regsearch import corpus, search


def test_every_cited_paragraph_exists_in_the_current_text():
    assert missing_citations() == []


def test_fcc_order_parsed_into_its_numbered_paragraphs():
    fcc = [c for c in corpus() if c["doc_id"] == "FCC 23-95"]
    assert [int(c["citation"].split("¶")[1]) for c in fcc] == list(range(1, len(fcc) + 1))
    assert len(fcc) >= 120
    lock = next(c for c in fcc if c["citation"] == "FCC 23-95 ¶41")
    assert "lock or freeze their account" in lock["text"]


def test_current_rule_sets_the_compliance_date_and_the_old_one_reserved_it():
    cur = [c for c in corpus() if c["citation"] == "47 CFR 64.2010(h)(9)" and c["status"] == "current"]
    old = [c for c in corpus() if c["citation"] == "47 CFR 64.2010(h)(2)" and c["status"] == "superseded"]
    assert "December 17, 2026" in cur[0]["text"]
    assert "[Reserved]" in old[0]["text"]


def test_version_filter_never_returns_superseded_text():
    for q in ("account lock SIM change", "port-out notification", "password composition rules"):
        assert all(h["status"] == "current" for h in search(q, k=10, current_only=True))


def test_retail_rules_do_not_claim_a_federal_basis():
    assert RULE_BASIS["R_SHIP"]["cites"] == [] and RULE_BASIS["R_ORD"]["cites"] == []
    b = basis_for(["R_ORD"], "device_order")
    assert b["rules"][0]["federal_rule"] is False and b["obligations"] == []


def test_sim_change_always_carries_its_notice_and_record_obligations():
    cites = {o["citation"] for o in basis_for([], "sim_change")["obligations"]}
    assert {"47 CFR 64.2010(h)(3)", "47 CFR 64.2010(h)(8)"} <= cites


@pytest.fixture(scope="module")
def client():
    from shipgate.api import app
    return TestClient(app)


def test_real_endpoints(client):
    assert client.get("/api/real/overview").status_code == 200
    r = client.get("/api/real/regulation/search", params={"q": "free account lock"}).json()
    assert r["items"] and all(i["status"] == "current" for i in r["items"])
    changed = {i["citation"] for i in client.get("/api/real/regulation/changed").json()["items"]}
    assert "47 CFR 64.2010(h)(4)" in changed
    rep = client.get("/api/real/replay", params={"limit": 5}).json()
    if rep["total"]:
        case = client.get(f"/api/real/replay/{rep['items'][0]['key']}").json()
        assert "regulatory_basis" in case
    assert "eval" in client.get("/api/proof").json()
    assert client.get("/api/investigate/examples").json()["items"]
