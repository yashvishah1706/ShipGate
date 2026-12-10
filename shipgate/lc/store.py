"""LangChain vector store over the policy corpus and the code/docs corpus.

FAISS through LangChain's VectorStore interface. pgvector would be the
production choice because it keeps vectors beside the case records in one
transactional database; its extension source is unreachable from this build
environment, so the store is built against the interface and FAISS is the
implementation here. Nothing above this module knows which one it is talking to.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from langchain_community.docstore.in_memory import InMemoryDocstore
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from ..config import DATA
from ..retrieval import looks_like_injection

STORE_DIR = DATA / "vectors"


def build_store(docs: list[Document], emb: Embeddings, name: str,
                batch: int = 4096, save: bool = True) -> FAISS:
    """Embed in batches and build a FAISS store with flags in metadata."""
    import faiss
    for d in docs:
        d.metadata.setdefault("injection_flag", looks_like_injection(d.page_content))
    vecs = []
    for i in range(0, len(docs), batch):
        vecs.append(np.asarray(emb.embed_documents(
            [d.page_content for d in docs[i:i + batch]]), dtype="float32"))
    X = np.vstack(vecs)
    index = faiss.IndexFlatIP(X.shape[1])     # vectors are L2-normalised: IP = cosine
    index.add(X)
    ids = [d.id or str(i) for i, d in enumerate(docs)]
    store = FAISS(embedding_function=emb, index=index,
                  docstore=InMemoryDocstore({i: d for i, d in zip(ids, docs)}),
                  index_to_docstore_id={k: v for k, v in enumerate(ids)},
                  normalize_L2=False)
    if save:
        store.save_local(str(STORE_DIR / name))
    return store


def load_store(name: str, emb: Embeddings) -> FAISS:
    return FAISS.load_local(str(STORE_DIR / name), emb,
                            allow_dangerous_deserialization=True)
