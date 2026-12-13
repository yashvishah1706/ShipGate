"""ShipGate API and analyst console.

Serves the review queue, runs the agent on demand, and records reviewer
decisions to the hash-chained attestation log. Nothing here takes an
irreversible action on its own: a hold is a proposal and a human either approves
or rejects it, and both outcomes are attested.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agent import build_graph, clean_evidence
from .attest import AttestationLog, shared_log
from .config import DATA, RESULTS, ROOT
from .register import load as load_register
from .frozen_index import load_policy_index

DEMO = DATA / "demo"
STATIC = ROOT / "static"
LOG_PATH = Path(os.environ.get("SHIPGATE_LOG", DATA / "attestation.jsonl"))

app = FastAPI(title="ShipGate", version="4.0")
from .real.regbasis import basis_for  # noqa: E402
from .api_real import proof_router, router as real_router  # noqa: E402

app.include_router(real_router)
app.include_router(proof_router)
_state: dict = {}


def _clean(v):
    if isinstance(v, float) and math.isnan(v):
        return None
    if hasattr(v, "item"):
        return v.item()
    return v


def _load():
    if _state:
        return _state
    chunks_path = DEMO / "chunks.jsonl"
    # Plain JSON, not parquet: loading pandas/pyarrow costs ~150 MB of memory,
    # which a 512 MB host cannot spare. Written by shipgate.demo_bundle.
    sessions_path = DEMO / "sessions.json"
    if not chunks_path.exists() or not sessions_path.exists():
        raise RuntimeError(
            "demo bundle missing: run `python -m shipgate.demo_bundle` first")
    chunks = [json.loads(l) for l in open(chunks_path)]
    index = load_policy_index(chunks)
    df = json.loads(sessions_path.read_text())
    _state["index"] = index
    _state["allowed"] = {c["chunk_id"] for c in chunks}
    reg = load_register()
    _state["register"] = reg
    # Thresholds come from the signed register. The index still has to find the
    # section a reviewer reads, and grounding still requires the register to
    # vouch for whatever is cited.
    _state["app"] = build_graph(index, allowed_chunk_ids=_state["allowed"],
                                register=reg)
    _state["df"] = df
    _state["log"] = shared_log(LOG_PATH)
    return _state


def _run_session(sid: int) -> dict:
    st = _load()
    r = next((x for x in st["df"] if x["session_id"] == sid), None)
    if r is None:
        raise HTTPException(404, f"session {sid} not in the demo bundle")
    ev = clean_evidence(r)
    out = st["app"].invoke({"evidence": ev, "transcript": r.get("transcript")})
    return {
        "session_id": sid,
        "evidence": {k: _clean(v) for k, v in ev.items()},
        "transcript": r.get("transcript"),
        "decision": out["decision"],
        "fired": out["fired"],
        "route": out["route"],
        "finding": out["finding"],
        "grounded": out["grounded"],
        "unsupported": out["unsupported"],
        "stale_citation": out["stale_citation"],
        "recovered_markers": out.get("recovered_markers", 0),
        "thresholds_recovered": out["thresholds"],
        "threshold_source": out.get("threshold_source"),
        "untrusted_in_top3": out.get("untrusted_in_top3", False),
        "citations": [
            {**c, "text": next(h["text"] for h in out["retrieved"]
                               if h["chunk_id"] == c["chunk_id"])}
            for c in out["citations"]],
        "regulatory_basis": basis_for(out["fired"], ev.get("action_type"), out.get("finding", "")),
        "ground_truth": {"label_decision": r.get("label_decision"),
                         "label_rules": r.get("label_rules"),
                         "is_fraud": bool(r.get("is_fraud")),
                         "fraud_type": r.get("fraud_type") or None},
    }


@app.get("/api/health")
def health():
    try:
        st = _load()
        return {"ok": True, "chunks": len(st["index"].chunks),
                "sessions": int(len(st["df"])),
                "signed_thresholds": len(st["register"]),
                "attestations": st["log"].n}
    except Exception as e:  # surfaced rather than hidden behind a 500
        return JSONResponse({"ok": False, "error": str(e)}, status_code=503)


@app.get("/api/queue")
def queue(limit: int = 40, only: str = "flagged"):
    st = _load()
    rows = st["df"]
    if only == "flagged":
        rows = [r for r in rows if r["label_decision"] != "ALLOW"]
    # Holds first: an escalated partner transfer is a real queue item but it is
    # not what a reviewer opens the console to look at.
    order = {"HOLD": 0, "ABSTAIN": 1, "ALLOW": 2}
    rows = sorted(rows, key=lambda r: (order.get(r["label_decision"], 3), -r["day"]))[:limit]
    done = _decisions()
    return {"count": len(rows), "items": [
        {"session_id": int(r["session_id"]), "day": int(r["day"]), "channel": r["channel"],
         "action_type": r["action_type"],
         "order_value_usd": _clean(r.get("order_value_usd")),
         "has_transcript": bool(r.get("transcript")),
         "expected": r["label_decision"],
         "review": done.get(int(r["session_id"]))}
        for r in rows]}


@app.get("/api/session/{sid}")
def session(sid: int):
    return _run_session(sid)


class Review(BaseModel):
    reviewer: str
    action: str           # approve_hold | reject_hold
    reason: str
    cited_doc_id: str | None = None


@app.post("/api/review/{sid}")
def review(sid: int, body: Review):
    if body.action not in ("approve_hold", "reject_hold"):
        raise HTTPException(400, "action must be approve_hold or reject_hold")
    if body.action == "reject_hold" and not body.cited_doc_id:
        # Releasing a held action without naming the section relied upon is
        # itself a control failure under the escalation section.
        raise HTTPException(400, "a release must cite the section relied upon")
    st = _load()
    res = _run_session(sid)
    from datetime import datetime, timezone
    rec = st["log"].append({
        "session_id": sid, "reviewer": body.reviewer, "action": body.action,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": "review queue",
        "reason": body.reason, "cited_doc_id": body.cited_doc_id,
        "agent_decision": res["decision"], "agent_rules": res["fired"],
        "agent_citations": [c["chunk_id"] for c in res["citations"]],
        "thresholds_recovered": res["thresholds_recovered"],
        "threshold_source": res.get("threshold_source"),
    })
    return {"attested": True, "seq": rec["seq"], "digest": rec["digest"]}


def _decisions() -> dict[int, dict]:
    """Latest human decision per session, from the log."""
    out: dict[int, dict] = {}
    for r in _load()["log"].records():
        rec = r["record"]
        if "session_id" in rec and "action" in rec:
            out[int(rec["session_id"])] = {"action": rec["action"], "reviewer": rec.get("reviewer"),
                                           "at": rec.get("at"), "seq": r["seq"]}
    return out


@app.get("/api/decisions")
def decisions(limit: int = 200):
    """Every decision a person made, newest first, with the tamper check."""
    log = _load()["log"]
    recs = log.records()
    intact, n = log.verify() if recs else (True, 0)
    items = []
    for r in reversed(recs[-limit:]):
        rec = r["record"]
        items.append({"seq": r["seq"], "digest": r["digest"], "prev": r["prev"],
                      "session_id": rec.get("session_id"), "action": rec.get("action"),
                      "reviewer": rec.get("reviewer"), "reason": rec.get("reason"),
                      "cited": rec.get("cited_doc_id") or rec.get("cited_rule"),
                      "agent_decision": rec.get("agent_decision"), "agent_rules": rec.get("agent_rules"),
                      "source": rec.get("source", "review queue"), "at": rec.get("at")})
    counts = {"held": sum(1 for i in items if i["action"] == "approve_hold"),
              "released": sum(1 for i in items if i["action"] == "reject_hold"),
              "declined": sum(1 for i in items if i["action"] == "decline_hold")}
    return {"chain_intact": intact, "records_checked": n, "counts": counts, "items": items,
            "storage": "temporary" if str(LOG_PATH).startswith("/tmp") else "file"}


@app.get("/api/attestation")
def attestation(limit: int = 20):
    st = _load()
    intact, n = (st["log"].verify() if LOG_PATH.exists() else (True, 0))
    recs = []
    if LOG_PATH.exists():
        with open(LOG_PATH) as f:
            recs = [json.loads(l) for l in f][-limit:]
    return {"chain_intact": intact, "records_checked": n, "recent": recs}


@app.get("/api/metrics")
def metrics():
    out = {}
    for name in ("eval_main.json", "attacks_ablations.json", "warehouse_analysis.json"):
        p = RESULTS / name
        if p.exists():
            out[name.replace(".json", "")] = json.loads(p.read_text())
    return out


_investigator = None


def _inv():
    global _investigator
    if _investigator is None:
        from .investigator import Investigator
        _investigator = Investigator()
    return _investigator


@app.get("/api/investigate/examples")
def investigate_examples(n: int = 6):
    """Accounts worth investigating: ones with a recent action the policy holds,
    and a couple without, so the agent can be seen clearing an account too."""
    rows = _load()["df"]

    def first_per_account(label, k):
        seen, out = set(), []
        for r in rows:
            if r["label_decision"] == label and r["account_id"] not in seen:
                seen.add(r["account_id"]); out.append(r)
                if len(out) == k:
                    break
        return out
    out = []
    for r, kind in [(r, "has a held action") for r in first_per_account("HOLD", n - 2)] + \
                   [(r, "no held action") for r in first_per_account("ALLOW", 2)]:
        out.append({"account_id": int(r["account_id"]), "note": kind, "action_type": r["action_type"]})
    return {"items": out}


@app.post("/api/investigate/{account_id}")
def investigate(account_id: int):
    """Run the tool-calling investigator. A proposed hold pauses for approval."""
    try:
        return _inv().start(account_id)
    except Exception as e:  # noqa: BLE001
        from .investigator import llm_error_text
        raise HTTPException(502, "The investigator failed: " + llm_error_text(e).split(": ", 1)[-1]) from e


class Approval(BaseModel):
    approve: bool
    reviewer: str


@app.post("/api/investigate/resume/{thread_id}")
def investigate_resume(thread_id: str, body: Approval):
    try:
        return _inv().resume(thread_id, body.approve, body.reviewer)
    except (KeyError, IndexError):
        raise HTTPException(404, "no paused investigation with that id (threads live in memory)")


from prometheus_client import make_asgi_app  # noqa: E402

app.mount("/metrics", make_asgi_app())

# The 3D presentation (presentation/), served at /presentation/ so it can be
# shared as a plain link.
PRESENTATION = Path(__file__).resolve().parent.parent / "presentation"


@app.get("/presentation", include_in_schema=False)
def presentation_slash():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/presentation/")


if PRESENTATION.exists():
    app.mount("/presentation", StaticFiles(directory=PRESENTATION, html=True), name="presentation")


@app.get("/")
def root():
    f = STATIC / "index.html"
    if not f.exists():
        raise HTTPException(404, "console not built")
    # Never cache the page itself: after a deploy it must point at the new files.
    return FileResponse(f, headers={"Cache-Control": "no-cache"})


if STATIC.exists():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
