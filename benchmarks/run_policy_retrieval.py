"""Policy retrieval benchmark: BM25 vs dense vs hybrid, on analyst phrasing.

60 questions written for this benchmark, half deliberately paraphrased away
from the corpus vocabulary. Gold is the governing policy family. Retrieval is
filtered to current revisions, exactly as the agent uses it. The questions were
written by the same author as the corpus, which flatters lexical matching on the
'lexical' half; the 'paraphrase' half is the fairer test.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shipgate.config import DATA, RESULTS  # noqa: E402
from shipgate.lc.embeddings import get_embeddings  # noqa: E402
from shipgate.lc.retriever import HybridPolicyRetriever  # noqa: E402
from shipgate.lc.store import load_store  # noqa: E402
from shipgate.retrieval import get_index  # noqa: E402


def score(ret, qs, k=5):
    rows = []
    for q in qs:
        ids = ret.ranked_ids(q["q"])[:k]
        fams = [ret.store.docstore.search(i).metadata["family"] for i in ids]
        rank = next((r for r, f in enumerate(fams) if f == q["gold"]), None)
        rows.append({"q": q["q"], "style": q["style"], "gold": q["gold"],
                     "top": fams[:3], "rank": rank})
    def agg(sub):
        n = len(sub) or 1
        return {"n": len(sub),
                "hit_at_1_pct": round(100 * sum(r["rank"] == 0 for r in sub) / n, 1),
                "hit_at_3_pct": round(100 * sum(r["rank"] is not None and r["rank"] < 3 for r in sub) / n, 1),
                "hit_at_5_pct": round(100 * sum(r["rank"] is not None for r in sub) / n, 1),
                "mrr": round(sum(1 / (r["rank"] + 1) for r in sub if r["rank"] is not None) / n, 3)}
    return {"all": agg(rows),
            "lexical": agg([r for r in rows if r["style"] == "lexical"]),
            "paraphrase": agg([r for r in rows if r["style"] == "paraphrase"]),
            "misses": [r for r in rows if r["rank"] != 0][:40]}


def main():
    qs = [json.loads(l) for l in open(ROOT / "benchmarks" / "policy_questions.jsonl")]
    emb = get_embeddings(cache=DATA / "vectors" / "policy_lsa.pkl")
    store = load_store("policy", emb)
    bm25 = get_index()
    out = {"embedder": getattr(emb, "name", type(emb).__name__),
           "questions": len(qs), "chunks": store.index.ntotal}
    for mode in ("bm25", "dense", "hybrid"):
        t = time.time()
        r = HybridPolicyRetriever(bm25=bm25, store=store, mode=mode, k=5)
        out[mode] = score(r, qs)
        out[mode]["ms_per_query"] = round(1000 * (time.time() - t) / len(qs), 1)
    (RESULTS / "retrieval_policy.json").write_text(json.dumps(out, indent=2))
    for mode in ("bm25", "dense", "hybrid"):
        a, l, p = out[mode]["all"], out[mode]["lexical"], out[mode]["paraphrase"]
        print(f"{mode:7s} all hit@1={a['hit_at_1_pct']:5}% hit@3={a['hit_at_3_pct']:5}% mrr={a['mrr']}"
              f" | lexical hit@1={l['hit_at_1_pct']:5}% | paraphrase hit@1={p['hit_at_1_pct']:5}%"
              f" hit@3={p['hit_at_3_pct']:5}% | {out[mode]['ms_per_query']} ms/q")


if __name__ == "__main__":
    main()
