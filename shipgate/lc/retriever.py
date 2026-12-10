"""Hybrid retriever as a LangChain BaseRetriever.

Two ranked lists -- lexical BM25 and dense vectors -- fused by reciprocal rank
fusion. RRF is used rather than score blending because the two scores live on
unrelated scales and any blend weight would be a tuned constant; RRF needs only
ranks. Governance filters apply to both lists before fusion: only current
revisions, and nothing that looks like planted instructions.
"""
from __future__ import annotations

import re
from typing import Any

import numpy as np
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict

from ..retrieval import PolicyIndex


def rrf(rankings: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for r, doc_id in enumerate(ranking):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + r + 1)
    return sorted(scores.items(), key=lambda x: -x[1])


class HybridPolicyRetriever(BaseRetriever):
    """mode: 'bm25' | 'dense' | 'hybrid'."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    bm25: Any                  # shipgate.retrieval.PolicyIndex
    store: Any                 # langchain FAISS store over the same chunks
    k: int = 6
    mode: str = "hybrid"
    current_only: bool = True
    injection_filter: bool = True
    fetch_k: int = 60

    def _allowed(self, meta: dict) -> bool:
        if self.current_only and meta.get("status") not in (None, "current"):
            return False
        if self.injection_filter and meta.get("injection_flag"):
            return False
        return True

    def _bm25_ids(self, query: str) -> list[str]:
        hits = self.bm25.search([query], k=self.fetch_k, mode="bm25",
                                current_only=self.current_only,
                                injection_filter=self.injection_filter)[0]
        return [h["chunk_id"] for h in hits]

    def _dense_ids(self, query: str) -> list[str]:
        vec = self.store.embedding_function.embed_query(query)
        pairs = self.store.similarity_search_with_score_by_vector(
            vec, k=self.fetch_k, fetch_k=self.fetch_k * 8,
            filter=lambda m: self._allowed(m))
        return [d.metadata.get("chunk_id") or d.id for d, _ in pairs]

    def ranked_ids(self, query: str) -> list[str]:
        if self.mode == "bm25":
            return self._bm25_ids(query)
        if self.mode == "dense":
            return self._dense_ids(query)
        return [i for i, _ in rrf([self._bm25_ids(query), self._dense_ids(query)])]

    def _get_relevant_documents(self, query: str, *,
                                run_manager: CallbackManagerForRetrieverRun) -> list[Document]:
        out = []
        for cid in self.ranked_ids(query)[: self.k]:
            d = self.store.docstore.search(cid)
            if isinstance(d, Document):
                out.append(d)
        return out


_STOP = frozenset("""a an and are as at be by can do does for from how i if in is it of on or
the this that to what when where which who why with we our you your there their
into does did has have get gets used use using way""".split())
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
_DEF = re.compile(r"^\s*(?:def|class|public|private|static|export|function|const|resource|record|enum|"
                  r"interface|alert|record:|- alert:)\s*[^\n]*", re.M)


def code_tokens(text: str) -> list[str]:
    """Identifiers kept whole and also split: looks_like_injection gives
    looks_like_injection, looks, like, injection; partitionKey gives partitionkey,
    partition, key. English filler words are dropped."""
    out = []
    for w in _IDENT.findall(text):
        lw = w.lower()
        parts = [p.lower() for piece in w.split("_") for p in _CAMEL.findall(piece)]
        if lw not in _STOP:
            out.append(lw)
        if len(parts) > 1:
            out.extend(p for p in parts if p not in _STOP and len(p) > 1)
    return out


class BM25:
    def __init__(self, docs_tokens: list[list[str]], k1: float = 1.2, b: float = 0.75):
        from collections import Counter
        self.k1, self.b = k1, b
        self.tf = [Counter(t) for t in docs_tokens]
        self.len = np.array([len(t) for t in docs_tokens], dtype=float)
        self.avg = float(self.len.mean()) if len(self.len) else 1.0
        df: dict[str, int] = {}
        for c in self.tf:
            for w in c:
                df[w] = df.get(w, 0) + 1
        n = len(docs_tokens)
        self.idf = {w: float(np.log(1 + (n - d + 0.5) / (d + 0.5))) for w, d in df.items()}

    def scores(self, q_tokens: list[str]) -> np.ndarray:
        s = np.zeros(len(self.tf))
        norm = self.k1 * (1 - self.b + self.b * self.len / self.avg)
        for w in set(q_tokens):
            idf = self.idf.get(w)
            if idf is None:
                continue
            f = np.array([c.get(w, 0) for c in self.tf], dtype=float)
            s += idf * f * (self.k1 + 1) / (f + norm)
        return s


class CodeDocsRetriever(BaseRetriever):
    """Search over the repository: lexical, dense, or both fused by RRF.

    lexical='bm25' (default) tokenises like code -- identifiers split on _ and
    camelCase -- and indexes each chunk with its path and the names it defines,
    so 'where is the linkage union-find' reaches linkage.py. lexical='tfidf' is
    the first version, kept as the baseline it replaced.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    store: Any
    lexical: Any
    ids: list
    k: int = 5
    mode: str = "hybrid"
    fetch_k: int = 40
    lexical_kind: str = "bm25"

    @staticmethod
    def _index_text(d: Document) -> str:
        path = d.metadata.get("path", "")
        names = " ".join(_DEF.findall(d.page_content))
        # path and definitions repeated: a chunk is about what it defines
        return f"{path} {path} {names} {names} {d.page_content}"

    @classmethod
    def build(cls, store, docs: list[Document], lexical_kind: str = "bm25", **kw) -> "CodeDocsRetriever":
        if lexical_kind == "tfidf":
            from sklearn.feature_extraction.text import TfidfVectorizer
            vec = TfidfVectorizer(lowercase=True, token_pattern=r"(?u)\b[a-zA-Z_][a-zA-Z0-9_]+\b",
                                  sublinear_tf=True, ngram_range=(1, 2), min_df=1)
            X = vec.fit_transform([d.page_content + " " + d.metadata.get("path", "") for d in docs])
            lex = (vec, X)
        else:
            lex = BM25([code_tokens(cls._index_text(d)) for d in docs])
        return cls(store=store, lexical=lex, ids=[d.id for d in docs],
                   lexical_kind=lexical_kind, **kw)

    def lexical_scores(self, q: str) -> np.ndarray:
        if self.lexical_kind == "tfidf":
            vec, X = self.lexical
            return (X @ vec.transform([q]).T).toarray().ravel()
        return self.lexical.scores(code_tokens(q))

    def _lex_ids(self, q: str) -> list[str]:
        s = self.lexical_scores(q)
        top = np.argsort(-s)[: self.fetch_k]
        return [self.ids[i] for i in top if s[i] > 0]

    def _dense_ids(self, q: str) -> list[str]:
        pairs = self.store.similarity_search_with_score_by_vector(
            self.store.embedding_function.embed_query(q), k=self.fetch_k)
        return [d.id for d, _ in pairs]

    def ranked(self, q: str) -> list[tuple[str, float]]:
        if self.mode == "lexical":
            return [(i, 1.0 / (r + 1)) for r, i in enumerate(self._lex_ids(q))]
        if self.mode == "dense":
            return [(i, 1.0 / (r + 1)) for r, i in enumerate(self._dense_ids(q))]
        return rrf([self._lex_ids(q), self._dense_ids(q)])

    def _get_relevant_documents(self, query: str, *,
                                run_manager: CallbackManagerForRetrieverRun) -> list[Document]:
        out = []
        for cid, _ in self.ranked(query)[: self.k]:
            d = self.store.docstore.search(cid)
            if isinstance(d, Document):
                out.append(d)
        return out
