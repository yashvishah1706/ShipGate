"""Ask the repository a question; get file:line citations or "not here".

    python -m shipgate.ask "how does the gateway behave if no decision arrives?"

Retrieval is code-aware BM25 over the repository's code, config and docs (the
best configuration in results/retrieval_code.json). Below the abstention
threshold -- chosen on held-out questions -- it says the repository does not
cover the question instead of returning the nearest file. With ANTHROPIC_API_KEY
set, Claude writes a short answer from the retrieved chunks only and every
answer keeps the citations; without it, the cited chunks are the answer.
"""
from __future__ import annotations

import json
import os
import sys
from functools import lru_cache

from .config import RESULTS
from .lc.loaders import CodeDocsLoader
from .lc.retriever import BM25, CodeDocsRetriever, code_tokens


@lru_cache(maxsize=1)
def _index():
    docs = list(CodeDocsLoader().lazy_load())
    bm = BM25([code_tokens(CodeDocsRetriever._index_text(d)) for d in docs])
    thr = 8.0
    p = RESULTS / "retrieval_code.json"
    if p.exists():
        thr = json.loads(p.read_text())["bm25_code"]["abstention"]["threshold_from_dev"]
    return docs, bm, thr


def ask(question: str, k: int = 4) -> dict:
    docs, bm, thr = _index()
    s = bm.scores(code_tokens(question))
    order = s.argsort()[::-1][:k]
    if s[order[0]] < thr:
        return {"answer": "The repository does not appear to cover this.", "citations": [],
                "abstained": True, "top_score": round(float(s[order[0]]), 2), "threshold": thr}
    hits = [docs[i] for i in order]
    cites = [h.id for h in hits]
    answer = "\n\n".join(f"[{h.id}]\n{h.page_content[:600]}" for h in hits[:2])
    if os.environ.get("ANTHROPIC_API_KEY"):
        from langchain_anthropic import ChatAnthropic
        llm = ChatAnthropic(model=os.environ.get("SHIPGATE_LLM_MODEL", "claude-sonnet-5-5"),
                            max_tokens=600)  # newer models refuse a non-default temperature
        ctx = "\n\n".join(f"[{h.id}]\n{h.page_content}" for h in hits)
        msg = llm.invoke(
            "Answer the question using only the excerpts. Cite excerpts by their [path:lines] "
            "label after each claim. If the excerpts do not answer it, say so.\n\n"
            f"Question: {question}\n\nExcerpts:\n{ctx}")
        answer = msg.content if isinstance(msg.content, str) else str(msg.content)
    return {"answer": answer, "citations": cites, "abstained": False,
            "top_score": round(float(s[order[0]]), 2), "threshold": thr}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: python -m shipgate.ask \"your question\"")
    r = ask(" ".join(sys.argv[1:]))
    print(r["answer"] if r["abstained"] else "\n".join(r["citations"]))
