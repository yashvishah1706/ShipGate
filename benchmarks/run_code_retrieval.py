"""Code-and-docs retrieval benchmark ("ask the repository").

72 questions over this repository's own code, config and docs: 30 that use the
code's identifiers (lexical), 30 phrased the way a new engineer or an analyst
would ask with none of them (paraphrase), and 12 about things the repository
does not contain (out of scope), which must be answered "not here" rather than
with the nearest file.

Gold is the file (or files) that answer the question; an answer cites
path:start-end lines. The abstention threshold is chosen on the odd-numbered
questions and reported on the even-numbered ones, so it is not tuned on the
numbers it is scored on. The questions were written by the author of the code,
which flatters lexical matching; the paraphrase half is the fairer test.

History, disclosed because it bears on the numbers: the first version
(tfidf_v0) was run, its failures read, and the lexical side rebuilt once with
code-aware tokenisation and BM25 (bm25_code). That change was generic -- split
identifiers, drop filler words, index what a chunk defines -- not fitted to
particular questions, but it was made after seeing this question set.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from langchain_community.vectorstores import FAISS  # noqa: E402

from shipgate.config import RESULTS  # noqa: E402
from shipgate.lc.embeddings import LSAEmbeddings  # noqa: E402
from shipgate.lc.loaders import CodeDocsLoader  # noqa: E402
from shipgate.lc.retriever import CodeDocsRetriever  # noqa: E402

K = 5


def main():
    docs = list(CodeDocsLoader().lazy_load())
    # Questions about the benchmark itself would find their own text.
    docs = [d for d in docs if "benchmarks/" not in d.metadata["path"]]
    emb = LSAEmbeddings(dim=128).fit([d.page_content for d in docs])
    store = FAISS.from_documents(docs, emb, ids=[d.id for d in docs],
                                 distance_strategy="MAX_INNER_PRODUCT")
    qs = [json.loads(l) for l in open(ROOT / "benchmarks" / "code_questions.jsonl")]
    path_of = {d.id: d.metadata["path"] for d in docs}

    out = {"chunks": len(docs), "files": len(set(path_of.values())), "questions": len(qs)}
    configs = {"tfidf_v0": ("lexical", "tfidf"), "bm25_code": ("lexical", "bm25"),
               "dense_lsa": ("dense", "bm25"), "hybrid_bm25_lsa": ("hybrid", "bm25")}
    for name, (mode, lex) in configs.items():
        ret = CodeDocsRetriever.build(store, docs, mode=mode, k=K, lexical_kind=lex)
        rows = []
        for i, q in enumerate(qs):
            ranked = ret.ranked(q["q"])
            ids = [cid for cid, _ in ranked]
            files = []
            for cid in ids:
                if path_of[cid] not in files:
                    files.append(path_of[cid])
            rank = next((r for r, f in enumerate(files[:K]) if f in q["gold"]), None)
            top_lex = float(ret.lexical_scores(q["q"]).max())
            rows.append({"i": i, "type": q["type"], "rank": rank, "top_lex": top_lex,
                         "cite": ids[0] if ids else None})

        def agg(sub):
            n = len(sub) or 1
            return {"n": len(sub),
                    "file_hit_at_1_pct": round(100 * sum(r["rank"] == 0 for r in sub) / n, 1),
                    "file_hit_at_3_pct": round(100 * sum(r["rank"] is not None and r["rank"] < 3 for r in sub) / n, 1),
                    "mrr": round(sum(1 / (r["rank"] + 1) for r in sub if r["rank"] is not None) / n, 3)}
        inscope = [r for r in rows if r["type"] != "out_of_scope"]
        res = {"all_in_scope": agg(inscope),
               "lexical_questions": agg([r for r in rows if r["type"] == "lexical"]),
               "paraphrase_questions": agg([r for r in rows if r["type"] == "paraphrase"])}

        # Abstention on the lexical score: pick the threshold on odd questions.
        dev = [r for r in rows if r["i"] % 2 == 1]
        test = [r for r in rows if r["i"] % 2 == 0]
        def acc(rs, t):
            ok = 0
            for r in rs:
                abstain = r["top_lex"] < t
                if r["type"] == "out_of_scope":
                    ok += abstain
                else:
                    ok += (not abstain) and r["rank"] == 0
            return ok / len(rs)
        cands = sorted({round(r["top_lex"], 4) for r in dev})
        best = max(cands, key=lambda t: acc(dev, t))
        oos = [r for r in test if r["type"] == "out_of_scope"]
        ins = [r for r in test if r["type"] != "out_of_scope"]
        res["abstention"] = {
            "threshold_from_dev": best,
            "test_out_of_scope_abstained": f"{sum(r['top_lex'] < best for r in oos)}/{len(oos)}",
            "test_in_scope_wrongly_abstained": f"{sum(r['top_lex'] < best for r in ins)}/{len(ins)}",
            "test_answer_or_abstain_correct_pct": round(100 * acc(test, best), 1)}
        res["example_citation"] = rows[0]["cite"]
        out[name] = res
    (RESULTS / "retrieval_code.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
