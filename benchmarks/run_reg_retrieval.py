"""Retrieval over the real regulatory corpus (FCC 23-95, 47 CFR 64.2010 and
52.37 in two eCFR versions, NIST SP 800-63B 2017 and -4).

40 questions with gold citations taken from the documents themselves; 14 are
marked current_only, where an older version says something different (most
sharply: the 2025 eCFR text has the notification, lock and recordkeeping
paragraphs "[Reserved]"). Measured with and without the version filter.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from shipgate.config import RESULTS  # noqa: E402
from shipgate.real.regsearch import corpus, search  # noqa: E402


def is_gold(hit, q):
    if q.get("current_only") and hit["status"] != "current":
        return False
    return any(hit["citation"] == g or hit["citation"].startswith(g + " ") or
               (g.startswith("NIST") and hit["citation"].startswith(g)) for g in q["gold"])


def main():
    qs = [json.loads(l) for l in open(ROOT / "benchmarks" / "reg_questions.jsonl")]
    out = {"chunks": len(corpus()), "questions": len(qs),
           "current_only_questions": sum(bool(q.get("current_only")) for q in qs)}
    for name, cur in (("bm25_version_filter", True), ("bm25_no_filter", False)):
        h1 = h3 = stale1 = stale3 = 0
        misses = []
        for q in qs:
            hits = search(q["q"], k=3, current_only=cur)
            ranks = [i for i, h in enumerate(hits) if is_gold(h, q)]
            h1 += bool(ranks and ranks[0] == 0)
            h3 += bool(ranks)
            if q.get("current_only"):
                stale1 += bool(hits and hits[0]["status"] != "current")
                stale3 += any(h["status"] != "current" for h in hits)
            if not ranks:
                misses.append({"q": q["q"], "got": [h["chunk_id"] for h in hits]})
        n, nc = len(qs), out["current_only_questions"]
        out[name] = {"hit_at_1_pct": round(100 * h1 / n, 1), "hit_at_3_pct": round(100 * h3 / n, 1),
                     "superseded_cited_first_pct_of_versioned_q": round(100 * stale1 / nc, 1),
                     "superseded_in_top3_pct_of_versioned_q": round(100 * stale3 / nc, 1),
                     "misses": misses}
    (RESULTS / "retrieval_real_regulation.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(json.dumps({k: (v if not isinstance(v, dict) else {a: b for a, b in v.items() if a != "misses"})
                      for k, v in out.items()}, indent=1, ensure_ascii=False))
    for m in out["bm25_version_filter"]["misses"]:
        print("MISS", m["q"][:70], m["got"])


if __name__ == "__main__":
    main()
