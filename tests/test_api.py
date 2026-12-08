import json
import pytest
from fastapi.testclient import TestClient

from shipgate import api
from shipgate.config import DATA

pytestmark = pytest.mark.skipif(
    not (DATA / "demo" / "sessions.parquet").exists(),
    reason="demo bundle not built")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    api.LOG_PATH = tmp_path_factory.mktemp("att") / "log.jsonl"
    api._state.clear()
    return TestClient(api.app)


def test_health_reports_the_loaded_bundle(client):
    r = client.get("/api/health").json()
    assert r["ok"] and r["chunks"] > 1000 and r["sessions"] > 100


def test_queue_returns_only_flagged_sessions(client):
    r = client.get("/api/queue?limit=25").json()
    assert r["count"] > 0
    assert all(i["expected"] != "ALLOW" for i in r["items"])


def test_session_returns_a_decision_with_citations(client):
    sid = client.get("/api/queue?limit=1").json()["items"][0]["session_id"]
    d = client.get(f"/api/session/{sid}").json()
    assert d["decision"] in ("HOLD", "ALLOW", "ABSTAIN")
    assert d["citations"] and all(c["text"] for c in d["citations"])
    assert "se_marker_count" in d["evidence"] and d["evidence"]["se_marker_count"] == 0


def test_unknown_session_is_404(client):
    assert client.get("/api/session/999999999").status_code == 404


def test_release_without_a_cited_section_is_rejected(client):
    sid = client.get("/api/queue?limit=1").json()["items"][0]["session_id"]
    r = client.post(f"/api/review/{sid}",
                    json={"reviewer": "qa", "action": "reject_hold", "reason": "looks fine"})
    assert r.status_code == 400


def test_unknown_action_is_rejected(client):
    sid = client.get("/api/queue?limit=1").json()["items"][0]["session_id"]
    r = client.post(f"/api/review/{sid}",
                    json={"reviewer": "qa", "action": "delete_everything", "reason": "x"})
    assert r.status_code == 400


def test_approval_is_attested_and_the_chain_verifies(client):
    sid = client.get("/api/queue?limit=1").json()["items"][0]["session_id"]
    r = client.post(f"/api/review/{sid}",
                    json={"reviewer": "qa", "action": "approve_hold",
                          "reason": "destination concentration"}).json()
    assert r["attested"] and len(r["digest"]) == 64
    a = client.get("/api/attestation").json()
    assert a["chain_intact"] and a["records_checked"] >= 1


def test_attested_record_captures_what_the_agent_relied_on(client):
    sid = client.get("/api/queue?limit=2").json()["items"][1]["session_id"]
    client.post(f"/api/review/{sid}", json={"reviewer": "qa", "action": "reject_hold",
                                            "reason": "verified out of band",
                                            "cited_doc_id": "POL-ORD-v3"})
    rec = client.get("/api/attestation?limit=1").json()["recent"][-1]["record"]
    assert rec["cited_doc_id"] == "POL-ORD-v3"
    assert "agent_citations" in rec and "thresholds_recovered" in rec


def test_console_is_served(client):
    assert client.get("/").status_code == 200
