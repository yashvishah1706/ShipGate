"""pgvector store through LangChain's PGVector integration.

Production shape: vectors live in Postgres beside the case records and the
attestation log, so a decision, the evidence it read and the passages it cited
can be written in one transaction. An HNSW index serves cosine search.
"""
from __future__ import annotations

import os
import time

import numpy as np
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

PG_URL = os.environ.get(
    "SHIPGATE_PG_URL", "postgresql+psycopg://shipgate@/shipgate?host=/tmp&port=5433")


def pg_store(emb: Embeddings, collection: str, dim: int):
    from langchain_postgres import PGVector
    return PGVector(embeddings=emb, collection_name=collection, connection=PG_URL,
                    embedding_length=dim, use_jsonb=True, create_extension=True)


def load_into_pg(docs: list[Document], vectors: np.ndarray, emb: Embeddings,
                 collection: str, batch: int = 2000) -> dict:
    store = pg_store(emb, collection, vectors.shape[1])
    store.delete_collection()
    store = pg_store(emb, collection, vectors.shape[1])
    t = time.time()
    for i in range(0, len(docs), batch):
        part = docs[i:i + batch]
        store.add_embeddings(texts=[d.page_content for d in part],
                             embeddings=vectors[i:i + batch].tolist(),
                             metadatas=[d.metadata for d in part],
                             ids=[d.id for d in part])
    load_s = time.time() - t
    import psycopg
    with psycopg.connect("dbname=shipgate user=shipgate host=/tmp port=5433") as cx:
        cx.execute("SET maintenance_work_mem = '512MB'")
        t = time.time()
        cx.execute("DROP INDEX IF EXISTS shipgate_hnsw")
        cx.execute("CREATE INDEX shipgate_hnsw ON langchain_pg_embedding "
                   "USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)")
        idx_s = time.time() - t
        n = cx.execute("SELECT count(*) FROM langchain_pg_embedding e JOIN langchain_pg_collection c "
                       "ON e.collection_id = c.uuid WHERE c.name = %s", (collection,)).fetchone()[0]
    return {"rows": int(n), "load_s": round(load_s, 1), "hnsw_build_s": round(idx_s, 1)}
