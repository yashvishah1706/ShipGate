"""Embeddings behind LangChain's Embeddings interface.

Two implementations, selected by SHIPGATE_EMBEDDINGS:

  lsa  (default) latent-semantic dense vectors: TF-IDF followed by truncated
       SVD, fitted on the corpus they will search. No pretrained model, no
       download. This is the honest default for an environment where model
       hubs are unreachable, and it is named for what it is.
  hf   a pretrained sentence-transformer through LangChain's HuggingFace
       integration. Needs the model hub to be reachable.

The vector store and retriever only see the Embeddings interface, so swapping
one for the other is a configuration change, and the retrieval benchmark
reports which one produced its numbers.
"""
from __future__ import annotations

import os
import pickle
from pathlib import Path

import numpy as np
from langchain_core.embeddings import Embeddings
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer

_TOKEN = r"(?u)\b[a-zA-Z][a-zA-Z0-9_]+\b"


class LSAEmbeddings(Embeddings):
    """Latent-semantic dense vectors fitted on a corpus. L2-normalised."""

    name = "lsa"

    def __init__(self, dim: int = 256, seed: int = 0):
        self.dim = dim
        self.seed = seed
        self.vec: TfidfVectorizer | None = None
        self.svd: TruncatedSVD | None = None

    def fit(self, texts: list[str]) -> "LSAEmbeddings":
        self.vec = TfidfVectorizer(lowercase=True, token_pattern=_TOKEN, min_df=2,
                                   sublinear_tf=True, ngram_range=(1, 2),
                                   max_features=200_000, dtype=np.float32)
        X = self.vec.fit_transform(texts)
        k = min(self.dim, X.shape[1] - 1, X.shape[0] - 1)
        self.svd = TruncatedSVD(n_components=k, random_state=self.seed)
        self.svd.fit(X)
        return self

    def _embed(self, texts: list[str]) -> np.ndarray:
        if self.vec is None:
            raise RuntimeError("LSAEmbeddings must be fitted before use")
        Z = self.svd.transform(self.vec.transform(texts)).astype("float32")
        Z /= (np.linalg.norm(Z, axis=1, keepdims=True) + 1e-9)
        return Z

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts).tolist()

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text])[0].tolist()

    def save(self, path: Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump({"dim": self.dim, "seed": self.seed,
                         "vec": self.vec, "svd": self.svd}, f)

    @classmethod
    def load(cls, path: Path) -> "LSAEmbeddings":
        with open(path, "rb") as f:
            d = pickle.load(f)
        e = cls(dim=d["dim"], seed=d["seed"])
        e.vec, e.svd = d["vec"], d["svd"]
        return e


def hf_embeddings(model: str = "sentence-transformers/all-MiniLM-L6-v2") -> Embeddings:
    from langchain_community.embeddings import HuggingFaceEmbeddings
    e = HuggingFaceEmbeddings(model_name=model,
                              encode_kwargs={"normalize_embeddings": True})
    e.name = "hf:" + model  # type: ignore[attr-defined]
    return e


def get_embeddings(texts_for_fit: list[str] | None = None,
                   cache: Path | None = None) -> Embeddings:
    """Factory. Returns a fitted embedder named by its .name attribute."""
    kind = os.environ.get("SHIPGATE_EMBEDDINGS", "lsa")
    if kind == "hf":
        return hf_embeddings()
    if cache and Path(cache).exists():
        return LSAEmbeddings.load(cache)
    if texts_for_fit is None:
        raise RuntimeError("LSA embeddings need texts to fit on, or a cached model")
    e = LSAEmbeddings().fit(texts_for_fit)
    if cache:
        e.save(cache)
    return e
