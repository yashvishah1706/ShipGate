"""Exact search (FAISS flat) vs approximate search (pgvector HNSW).

Two things this measures that are easy to get wrong:

1. Recall must be scored by distance, not by ID. About a tenth of the vectors
   here have an exact twin, so the top ten scores arrive in tied groups and
   "which ten IDs" is arbitrary. A result counts as correct if its exact score
   is at least the tenth-best exact score.

2. Filtered HNSW can return nothing. With a selective filter the planner
   misestimates the match count, picks the global index, walks the graph and
   post-filters -- and the matching rows are never reached. Measured three ways:
   the failure, an expression index that lets the planner choose an exact scan,
   and a partial HNSW index built over just the rows the filter keeps.
"""
from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import psycopg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from shipgate.config import DATA, RESULTS  # noqa: E402
from shipgate.lc.embeddings import LSAEmbeddings  # noqa: E402
from shipgate.lc.store import load_store  # noqa: E402

K = 10
DSN = "dbname=shipgate user=shipgate host=/tmp port=5433"
GOV = "cmetadata->>'family' <> 'RUNBOOK' AND cmetadata->>'status'='current'"


def main():
    emb = LSAEmbeddings.load(DATA / "vectors" / "policy_lsa_strat.pkl")
    fs = load_store("policy_strat", emb)
    n = fs.index.ntotal
    X = fs.index.reconstruct_n(0, n)
    ids = np.array([fs.index_to_docstore_id[i] for i in range(n)])
    pos = {cid: i for i, cid in enumerate(ids)}
    meta = [fs.docstore.search(i).metadata for i in ids]
    gov = np.array([m["family"] != "RUNBOOK" and m["status"] == "current" for m in meta])

    qs = [json.loads(l)["q"] for l in open(ROOT / "benchmarks" / "policy_questions.jsonl")]
    rng = random.Random(3)
    qs += [fs.docstore.search(ids[i]).page_content[:200] for i in rng.sample(range(n), 140)]
    Q = np.array([emb.embed_query(q) for q in qs], dtype="float32")

    cx = psycopg.connect(DSN, autocommit=True)
    coll = cx.execute("SELECT uuid FROM langchain_pg_collection WHERE name='policy'").fetchone()[0]
    _u, _inv, _cnt = np.unique(np.round(X, 5), axis=0, return_inverse=True, return_counts=True)
    dup = int((_cnt[_inv] > 1).sum())

    def score_recall(q, got, mask):
        s = X @ q
        if mask is not None:
            s = np.where(mask, s, -9)
        kth = np.sort(s)[::-1][K - 1]
        return sum(1 for g in got if g in pos and s[pos[g]] >= kth - 1e-4) / K

    def pg(q, where, ef=40, iterative=False):
        cx.execute(f"SET hnsw.ef_search = {ef}")
        cx.execute(f"SET hnsw.iterative_scan = {'relaxed_order' if iterative else 'off'}")
        v = "[" + ",".join(f"{x:.6f}" for x in q) + "]"
        t = time.perf_counter()
        rows = cx.execute(f"SELECT id FROM langchain_pg_embedding WHERE collection_id=%s "
                          f"{where} ORDER BY embedding <=> %s::vector LIMIT {K}",
                          (coll, v)).fetchall()
        return [r[0] for r in rows], 1000 * (time.perf_counter() - t)

    def measure(where, mask, **kw):
        rec, lat, short = [], [], 0
        for q in Q:
            got, ms = pg(q, where, **kw)
            rec.append(score_recall(q, got, mask))
            lat.append(ms)
            short += int(len(got) < K)
        return {"recall_at_10_pct": round(100 * float(np.mean(rec)), 2),
                "queries_short_of_k_pct": round(100 * short / len(Q), 2),
                "p50_ms": round(float(np.percentile(lat, 50)), 2),
                "p95_ms": round(float(np.percentile(lat, 95)), 2)}

    out = {"vectors": int(n), "queries": len(qs), "k": K,
           "vectors_with_an_exact_twin": dup,
           "recall_definition": "result correct if its exact score >= the 10th-best exact score"}

    out["ef_search_sweep"] = {ef: measure("", None, ef=ef) for ef in (40, 100, 200)}

    for idx in ("shipgate_family_idx", "shipgate_hnsw_gov"):
        cx.execute(f"DROP INDEX IF EXISTS {idx}")
    cx.execute("ANALYZE langchain_pg_embedding")
    sel = {"filter": "governing sections, current revision",
           "rows_matching": int(gov.sum()),
           "share_of_corpus_pct": round(100 * float(gov.mean()), 3)}
    sel["global_hnsw_post_filter"] = measure("AND " + GOV, gov)
    sel["global_hnsw_iterative_scan"] = measure("AND " + GOV, gov, iterative=True)
    cx.execute("CREATE INDEX shipgate_family_idx ON langchain_pg_embedding ((cmetadata->>'family'))")
    cx.execute("ANALYZE langchain_pg_embedding")
    sel["expression_index_exact_scan"] = measure("AND " + GOV, gov)
    cx.execute(f"CREATE INDEX shipgate_hnsw_gov ON langchain_pg_embedding "
               f"USING hnsw (embedding vector_cosine_ops) WHERE {GOV}")
    cx.execute("ANALYZE langchain_pg_embedding")
    sel["partial_hnsw_index"] = measure("AND " + GOV, gov)
    out["selective_filter"] = sel

    t = time.perf_counter()
    for q in Q:
        np.argsort(-(X @ q))[:K]
    out["faiss_flat_exact_ms_per_query"] = round(1000 * (time.perf_counter() - t) / len(Q), 2)
    (RESULTS / "vector_parity.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
