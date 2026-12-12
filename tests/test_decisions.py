"""Decisions from the review queue and the investigator land in one hash chain."""
import importlib
import os


def test_queue_and_investigator_share_one_chain(tmp_path, monkeypatch):
    monkeypatch.setenv("SHIPGATE_LOG", str(tmp_path / "log.jsonl"))
    import shipgate.api as A
    A = importlib.reload(A)
    from fastapi.testclient import TestClient
    from shipgate.investigator import Investigator, RecordedPlanner
    c = TestClient(A.app)
    q = c.get("/api/queue").json()["items"]
    assert c.post(f"/api/review/{q[0]['session_id']}", json={"reviewer": "R", "action": "approve_hold", "reason": "x"}).status_code == 200
    inv = Investigator(model=RecordedPlanner())
    r = inv.start(73420); inv.resume(r["thread_id"], True, "R")        # investigator writes in between
    r = inv.start(274314); inv.resume(r["thread_id"], False, "R")      # a declined hold is logged too
    assert c.post(f"/api/review/{q[1]['session_id']}", json={"reviewer": "R", "action": "reject_hold", "reason": "y",
                                                              "cited_doc_id": "POL-INS-v3"}).status_code == 200
    d = c.get("/api/decisions").json()
    assert d["chain_intact"] and d["records_checked"] == 4
    assert d["counts"] == {"held": 2, "released": 1, "declined": 1}
    status = {i["session_id"]: (i["review"] or {}).get("action") for i in c.get("/api/queue").json()["items"]}
    assert status[q[0]["session_id"]] == "approve_hold" and status[q[1]["session_id"]] == "reject_hold"
