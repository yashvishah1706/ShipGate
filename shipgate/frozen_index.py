"""The policy search index, prebuilt so the web server never loads scikit-learn.

`python -m shipgate.frozen_index` fits the normal PolicyIndex once (at build
time) and saves its arrays: the BM25 document matrix, the TF-IDF vocabulary and
idf weights, the SVD projection and the normalised document vectors. At run time
FrozenIndex rebuilds the two query transforms with plain NumPy and returns the
same ranking as PolicyIndex. tests/test_frozen_index.py checks they agree.

Why: scikit-learn pulls in pandas, and together they cost ~200 MB of memory,
which a 512 MB host cannot spare.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter

import numpy as np
import scipy.sparse as sp

from .config import DATA
from .retrieval import _TOKEN, looks_like_injection

PATH = DATA / "demo" / "policy_index.npz"
_RX = re.compile(_TOKEN)


def _fingerprint(chunks: list[dict]) -> str:
    h = hashlib.sha256()
    for c in chunks:
        h.update(c["chunk_id"].encode()); h.update(c["text"].encode())
    return h.hexdigest()[:16]


def freeze(chunks: list[dict], path=PATH) -> None:
    from .retrieval import PolicyIndex
    ix = PolicyIndex(chunks)
    cv_vocab = ix.cv.vocabulary_
    tf_vocab = ix.tfidf.vocabulary_
    W = ix.W.tocsr()
    np.savez_compressed(
        path,
        fingerprint=np.array(_fingerprint(chunks)),
        cv_terms=np.array(sorted(cv_vocab, key=cv_vocab.get)),
        tf_terms=np.array(sorted(tf_vocab, key=tf_vocab.get)),
        tf_idf=ix.tfidf.idf_.astype("float32"),
        svd_components=ix.svd.components_.astype("float32"),
        W_data=W.data, W_indices=W.indices, W_indptr=W.indptr, W_shape=np.array(W.shape),
        D=ix.D,
    )


class FrozenIndex:
    def __init__(self, chunks: list[dict], path=PATH):
        z = np.load(path)
        if str(z["fingerprint"]) != _fingerprint(chunks):
            raise ValueError("prebuilt index does not match these chunks; rebuild it")
        self.chunks = chunks
        self.cv_vocab = {t: i for i, t in enumerate(z["cv_terms"].tolist())}
        self.tf_vocab = {t: i for i, t in enumerate(z["tf_terms"].tolist())}
        self.tf_idf = z["tf_idf"]
        self.P = z["svd_components"].T.copy()          # vocab x dims
        self.W = sp.csr_matrix((z["W_data"], z["W_indices"], z["W_indptr"]),
                               shape=tuple(z["W_shape"]))
        self.WT = self.W.T.tocsr()
        self.D = z["D"]
        self.current_mask = np.array([c["status"] == "current" for c in chunks], dtype=bool)
        self.inj_mask = np.array([looks_like_injection(c["text"]) for c in chunks], dtype=bool)

    @staticmethod
    def _tokens(q: str) -> list[str]:
        return _RX.findall(q.lower())

    def _bm25(self, queries: list[str]) -> np.ndarray:
        out = np.zeros((len(queries), self.W.shape[0]), dtype="float32")
        for r, q in enumerate(queries):
            cols = sorted({self.cv_vocab[t] for t in self._tokens(q) if t in self.cv_vocab})
            if cols:
                out[r] = np.asarray(self.WT[cols].sum(axis=0)).ravel()
        return out

    def _lsa(self, queries: list[str]) -> np.ndarray:
        Q = np.zeros((len(queries), self.P.shape[1]), dtype="float32")
        for r, q in enumerate(queries):
            cnt = Counter(self.tf_vocab[t] for t in self._tokens(q) if t in self.tf_vocab)
            if not cnt:
                continue
            idx = np.fromiter(cnt.keys(), dtype=np.int64)
            val = np.fromiter(cnt.values(), dtype=np.float32) * self.tf_idf[idx]
            val /= (np.linalg.norm(val) + 1e-12)               # TfidfVectorizer's l2 norm
            Q[r] = val @ self.P[idx]
        Q /= (np.linalg.norm(Q, axis=1, keepdims=True) + 1e-9)
        return Q @ self.D.T

    # identical ranking logic to PolicyIndex.search
    from .retrieval import PolicyIndex as _PI
    search = _PI.search
    del _PI


def load_policy_index(chunks: list[dict]):
    """FrozenIndex if a matching prebuilt file exists, else fit PolicyIndex."""
    try:
        return FrozenIndex(chunks)
    except (FileNotFoundError, ValueError):
        from .retrieval import PolicyIndex
        return PolicyIndex(chunks)


if __name__ == "__main__":
    ch = [json.loads(l) for l in open(DATA / "demo" / "chunks.jsonl")]
    freeze(ch)
    print(f"wrote {PATH} ({PATH.stat().st_size/1e6:.1f} MB) for {len(ch)} chunks")
