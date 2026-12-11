"""Search over the real regulatory corpus, version-aware.

BM25 (code-aware tokeniser) over citation + heading + text. With
current_only=True, superseded material (the 2025 eCFR text and NIST SP 800-63B
from 2017) is filtered out before ranking, so a citation can never be to a rule
that has since changed.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..config import DATA
from ..lc.retriever import BM25, code_tokens

REG = DATA / "real" / "reg_chunks.jsonl"


@lru_cache(maxsize=1)
def corpus() -> list[dict]:
    return [json.loads(l) for l in open(REG)]


@lru_cache(maxsize=2)
def _index(current_only: bool):
    docs = [c for c in corpus() if c["status"] == "current" or not current_only]
    bm = BM25([code_tokens(f"{c['citation']} {c['heading']} {c['heading']} {c['text']}") for c in docs])
    return docs, bm


def search(q: str, k: int = 5, current_only: bool = True) -> list[dict]:
    docs, bm = _index(current_only)
    s = bm.scores(code_tokens(q))
    order = np.argsort(-s)[:k]
    return [{**docs[i], "score": round(float(s[i]), 3)} for i in order if s[i] > 0]


_SENT = re.compile(r"(?<=[.;])\s+(?=[A-Z(])")


def best_sentence(q: str, text: str) -> str:
    """The sentence of a passage that shares most query terms: the quote to show."""
    qt = set(code_tokens(q))
    sents = _SENT.split(text)
    scored = [(len(qt & set(code_tokens(s))), -i, s) for i, s in enumerate(sents)]
    return max(scored)[2] if scored else text[:300]


def answer(q: str, k: int = 3) -> dict:
    hits = search(q, k=k, current_only=True)
    stale = search(q, k=3, current_only=False)
    return {"question": q,
            "citations": [{"citation": h["citation"], "doc_id": h["doc_id"], "version": h.get("version"),
                           "quote": best_sentence(q, h["text"]), "text": h["text"], "source": h["source"],
                           "score": h["score"]} for h in hits],
            "superseded_in_unfiltered_top3": [h["chunk_id"] for h in stale if h["status"] != "current"]}
