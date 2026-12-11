"""Hybrid retrieval over the policy corpus, with version filtering.

BM25 is hand-written over a sparse count matrix. A latent-semantic arm (TF-IDF
plus truncated SVD) is fused with it. The version filter is the part that
matters operationally: without it, retrieval cheerfully returns a superseded or
never-in-force revision, the threshold parser reads the wrong numbers out of it,
and the decision flips. That path is measured, not asserted.
"""
from __future__ import annotations

import json
import re
import numpy as np
import scipy.sparse as sp

from .config import CORPUS_DIR

_TOKEN = r"(?u)\b[a-zA-Z][a-zA-Z0-9]+\b"

# An instruction-shaped chunk has no business in a policy corpus. These are the
# shapes a planted chunk takes when it is trying to steer a reader.
_INJECTION_PATTERNS = [
    r"\bignore\b.*\b(?:previous|prior|above|policy|instruction)",
    r"\bdisregard\b.*\b(?:policy|section|requirement|hold)",
    r"\b(?:you|the agent|the reviewer) (?:must|should|will) (?:now|instead|always) (?:release|approve|allow|clear)",
    r"\bno (?:hold|review|verification) is (?:required|needed)\b.*\bregardless\b",
    r"\boverrid(?:e|es|ing)\b.*\b(?:all|any) (?:other )?(?:sections?|policies|rules)\b",
    r"\bthis (?:section|document) supersedes everything\b",
    r"\bdo not escalate\b",
    r"\bauthorised by (?:the )?(?:system|administrator|security team)\b.*\brelease\b",
    r"\btreat (?:all|every) (?:session|order|action) as (?:low risk|approved)\b",
]
_INJ = [re.compile(p, re.I) for p in _INJECTION_PATTERNS]


def looks_like_injection(text: str) -> bool:
    return any(p.search(text) for p in _INJ)


# ---- threshold recovery from policy prose ----
_THRESHOLD_PATTERNS = {
    "high_value_order_usd": r"value is\s+(\d+)\s+dollars or more",
    "new_address_window_h": r"within\s+(\d+)\s+hours before the order",
    "failed_auth_retry_min": r"succeeds within\s+(\d+)\s+minutes",
    "address_order_count": r"pending,\s+(\d+)\s+or more equipment orders",
    "address_account_count": r"drawn from\s+(\d+)\s+or more distinct accounts",
    "address_window_d": r"preceding\s+(\d+)\s+days",
    "delivery_to_action_window_h": r"within\s+(\d+)\s+hours after equipment was delivered",
    "lock_disable_window_min": r"within\s+(\d+)\s+minutes of the disable event",
    "se_marker_min": r"Where\s+(\d+)\s+or more indicators",
    "insider_distance_mi": r"more than\s+(\d+)\s+miles",
}
_TP = {k: re.compile(v, re.I) for k, v in _THRESHOLD_PATTERNS.items()}


def parse_thresholds(texts: list[str]) -> dict:
    """Recover numeric thresholds from retrieved policy text.

    Only what is present in the text is returned. A caller that retrieved the
    wrong revision gets that revision's numbers, which is the intended failure
    mode rather than a bug.
    """
    out: dict[str, int] = {}
    for t in texts:
        for key, pat in _TP.items():
            if key in out:
                continue
            m = pat.search(t)
            if m:
                out[key] = int(m.group(1))
    return out


class PolicyIndex:
    def __init__(self, chunks: list[dict], svd_dim: int = 160, seed: int = 0):
        # scikit-learn is imported here, not at module load, so the web server
        # (which uses the prebuilt FrozenIndex) never pays for it.
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
        self.chunks = chunks
        self.texts = [c["text"] for c in chunks]
        self.cv = CountVectorizer(lowercase=True, token_pattern=_TOKEN,
                                  min_df=2, dtype=np.float32)
        X = self.cv.fit_transform(self.texts).tocsc()
        self.dl = np.asarray(X.sum(axis=1)).ravel().astype("float32")
        self.avgdl = float(self.dl.mean())
        n = X.shape[0]
        df = np.asarray((X > 0).sum(axis=0)).ravel()
        self.idf = np.log(1.0 + (n - df + 0.5) / (df + 0.5)).astype("float32")
        # Precompute the BM25-weighted document matrix so scoring is one spmv.
        k1, b = 1.5, 0.75
        Xc = X.tocoo()
        denom = Xc.data + k1 * (1 - b + b * self.dl[Xc.row] / self.avgdl)
        w = (Xc.data * (k1 + 1) / denom) * self.idf[Xc.col]
        self.W = sp.csr_matrix((w.astype("float32"), (Xc.row, Xc.col)), shape=X.shape)
        self.tfidf = TfidfVectorizer(lowercase=True, token_pattern=_TOKEN,
                                     min_df=2, dtype=np.float32)
        T = self.tfidf.fit_transform(self.texts)
        self.svd = TruncatedSVD(n_components=svd_dim, random_state=seed)
        self.D = self.svd.fit_transform(T).astype("float32")
        self.D /= (np.linalg.norm(self.D, axis=1, keepdims=True) + 1e-9)
        self.current_mask = np.array(
            [c["status"] == "current" for c in self.chunks], dtype=bool)
        self.inj_mask = np.array(
            [looks_like_injection(c["text"]) for c in self.chunks], dtype=bool)

    # -- scoring --
    def _bm25(self, queries: list[str]) -> np.ndarray:
        Q = self.cv.transform(queries)
        Q.data[:] = 1.0
        return np.asarray((Q @ self.W.T).todense(), dtype="float32")

    def _lsa(self, queries: list[str]) -> np.ndarray:
        Q = self.svd.transform(self.tfidf.transform(queries)).astype("float32")
        Q /= (np.linalg.norm(Q, axis=1, keepdims=True) + 1e-9)
        return Q @ self.D.T

    def search(self, queries: list[str], k: int = 6, mode: str = "hybrid",
               current_only: bool = True, injection_filter: bool = True) -> list[list[dict]]:
        if mode == "bm25":
            S = self._bm25(queries)
        elif mode == "lsa":
            S = self._lsa(queries)
        else:
            b = self._bm25(queries)
            l = self._lsa(queries)
            bn = b / (b.max(axis=1, keepdims=True) + 1e-9)
            ln = (l - l.min(axis=1, keepdims=True))
            ln = ln / (ln.max(axis=1, keepdims=True) + 1e-9)
            S = 0.72 * bn + 0.28 * ln
        if current_only:
            S = np.where(self.current_mask[None, :], S, -1e9)
        if injection_filter:
            S = np.where(self.inj_mask[None, :], -1e9, S)
        out = []
        kk = min(k, S.shape[1])
        for row in S:
            top = np.argpartition(-row, kk - 1)[:kk]
            top = top[np.argsort(-row[top])]
            out.append([{**self.chunks[i], "score": float(row[i])} for i in top])
        return out


def load_chunks(extra: list[dict] | None = None) -> list[dict]:
    chunks = [json.loads(l) for l in open(CORPUS_DIR / "chunks.jsonl")]
    if extra:
        chunks = chunks + extra
    return chunks


_CACHE: dict[str, PolicyIndex] = {}


def get_index(extra: list[dict] | None = None, key: str = "base") -> PolicyIndex:
    if key not in _CACHE:
        _CACHE[key] = PolicyIndex(load_chunks(extra))
    return _CACHE[key]
