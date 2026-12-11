"""API for the real-data side of the console: regulations, complaints, the
real-order replay, the payment-risk model, linked groups, the (h)(8) record.

Every endpoint reads a file produced by a script in this repository and says
where its data came from. If a file is absent (the public deploy does not ship
the Kaggle-derived samples, whose licence does not allow redistribution) the
endpoint says so instead of failing.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException

from .config import DATA, RESULTS

router = APIRouter(prefix="/api/real")
REAL = DATA / "real"


def _json(p: Path):
    if not p.exists():
        return None
    return json.loads(p.read_text())


@lru_cache(maxsize=1)
def _replay() -> list[dict]:
    p = REAL / "replay.jsonl"
    return [json.loads(l) for l in open(p)] if p.exists() else []


@router.get("/overview")
def overview():
    return {
        "orders": _json(RESULTS / "real_orders.json"),
        "orders_first_run": _json(RESULTS / "real_orders_first_run.json"),
        "payrisk": _json(RESULTS / "real_payrisk.json"),
        "regulation_retrieval": _json(RESULTS / "retrieval_real_regulation.json"),
        "complaints": _json(REAL / "fcc_complaints_summary.json"),
    }


@router.get("/replay")
def replay(offset: int = 0, limit: int = 200):
    rows = _replay()
    if not rows:
        return {"total": 0, "items": [], "note": "replay file not built: run experiments/run_real_orders.py"}
    offset %= len(rows)
    items = rows[offset:offset + limit]
    if len(items) < limit:
        items += rows[: limit - len(items)]
    return {"total": len(rows), "offset": offset, "items": items,
            "source": "decisions recorded in the real-order run (UCI Online Retail II + injected attack chains)"}


@router.get("/replay/{key}")
def replay_case(key: str):
    from .real.regbasis import basis_for
    row = next((r for r in _replay() if r["key"] == key), None)
    if not row:
        raise HTTPException(404, "not in the replay")
    return {**row, "regulatory_basis": basis_for(row["fired"], row["action_type"])}


@router.get("/regulation/search")
def reg_search(q: str, current_only: bool = True, k: int = 5):
    from .real.regsearch import best_sentence, search
    hits = search(q, k=k, current_only=current_only)
    return {"q": q, "current_only": current_only, "items": [
        {"citation": h["citation"], "doc_id": h["doc_id"], "status": h["status"], "version": h.get("version"),
         "heading": h["heading"], "quote": best_sentence(q, h["text"]), "text": h["text"],
         "source": h["source"], "score": h["score"]} for h in hits]}


@router.get("/regulation/versions")
def reg_versions(citation: str):
    """Both eCFR versions of one rule paragraph, for the side-by-side view."""
    from .real.regsearch import corpus
    rows = [c for c in corpus() if c["citation"] == citation and c["family"] == "CFR"]
    return {"citation": citation, "versions": sorted(
        [{"version": c.get("version"), "status": c["status"], "text": c["text"]} for c in rows],
        key=lambda x: x["version"] or "")}


@router.get("/regulation/changed")
def reg_changed():
    """Rule paragraphs whose text differs between the 2025 and 2026 eCFR versions."""
    from .real.regsearch import corpus
    by = {}
    for c in corpus():
        if c["family"] == "CFR":
            by.setdefault(c["citation"], {})[c["status"]] = c["text"]
    return {"items": [{"citation": k, "before": v.get("superseded"), "now": v.get("current")}
                      for k, v in sorted(by.items()) if v.get("superseded") != v.get("current")]}


@router.get("/payrisk/sample")
def payrisk_sample(limit: int = 300):
    rows = _json(REAL / "payrisk_sample.json")
    if rows is None:
        return {"available": False, "items": [],
                "note": "The individual transactions can't be published (Kaggle data licence), so this chart only appears when the project runs on its own computer. The totals above are all real."}
    return {"available": True, "items": rows[:limit]}


@router.get("/rings")
def rings():
    rows = _json(REAL / "rings.json")
    if rows is not None:
        return {"available": True, "source": "ieee", "items": rows}
    # The Kaggle rings cannot be published; fall back to ShipGate's own test
    # accounts' linked groups (shipgate/real/test_rings.py), labelled as such.
    test = _json(DATA / "demo" / "test_rings.json")
    if test is not None:
        return {"available": True, "source": "test", "items": test,
                "note": "Real IEEE-CIS rings are not shipped in this deploy (Kaggle data licence)."}
    return {"available": False, "items": [], "note": "rings not shipped in this deploy (Kaggle data licence)"}


@router.get("/recordkeeping")
def recordkeeping():
    p = REAL / "recordkeeping.json"
    if p.exists():
        return json.loads(p.read_text())
    from .real.recordkeeping import report
    return report()


proof_router = APIRouter()


@proof_router.get("/api/proof")
def proof():
    a = _json(RESULTS / "attacks_ablations.json") or {}
    return {
        "eval": _json(RESULTS / "eval_main.json"),
        "attacks": {"poisoned_register": a.get("attack_register"), "poisoned_no_defence": a.get("attack_no_defence")},
        "stream": _json(RESULTS / "stream.json"),
        "e2e": _json(RESULTS / "e2e.json"),
        "mutation": _json(RESULTS / "mutation.json"),
        "parity": _json(RESULTS / "feature_parity.json"),
        "reg": _json(RESULTS / "retrieval_real_regulation.json"),
    }
