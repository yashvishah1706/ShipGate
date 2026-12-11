"""Build a small, deployable slice of the project.

The full artefact is a 1.5M-session warehouse and an 89,768-chunk index, which
is not something to push to a hosting platform. This writes a bundle that keeps
the whole code path intact -- real retrieval over a real index, real policy
versions, real agent -- at a size that deploys: every governing policy document,
a slice of the distractor corpus so retrieval still has to discriminate, and a
sample of sessions weighted toward the ones worth looking at.
"""
from __future__ import annotations

import json

from .config import DATA, CORPUS_DIR
from .features import connect

DEMO = DATA / "demo"
KEEP_DISTRACTOR_DOCS = 1_200
N_SESSIONS = 2_500


def build() -> dict:
    DEMO.mkdir(parents=True, exist_ok=True)
    chunks = [json.loads(l) for l in open(CORPUS_DIR / "chunks.jsonl")]
    gov = [c for c in chunks if not c["doc_id"].startswith("RUN-")]
    run_docs = sorted({c["doc_id"] for c in chunks if c["doc_id"].startswith("RUN-")})
    keep = set(run_docs[:KEEP_DISTRACTOR_DOCS])
    dist = [c for c in chunks if c["doc_id"] in keep]
    out_chunks = gov + dist
    with open(DEMO / "chunks.jsonl", "w") as f:
        for c in out_chunks:
            f.write(json.dumps(c) + "\n")

    con = connect()
    # Weight the sample toward holds, abstentions and planted fraud so the queue
    # has something in it, and keep a block of ordinary traffic for contrast.
    df = con.execute(f"""
        WITH ranked AS (
          SELECT s.*, t.text AS transcript,
                 row_number() OVER (PARTITION BY s.label_decision, s.is_fraud
                                    ORDER BY hash(s.session_id)) AS rn
          FROM sessions s LEFT JOIN transcripts t USING (session_id)
        )
        SELECT * EXCLUDE (rn) FROM ranked
        WHERE (label_decision <> 'ALLOW' AND rn <= 600)
           OR (is_fraud AND rn <= 400)
           OR (label_decision = 'ALLOW' AND NOT is_fraud AND rn <= 900)
        LIMIT {N_SESSIONS}
    """).fetchdf()
    df.to_parquet(DEMO / "sessions.parquet", index=False)
    # The web server reads this JSON copy so it never has to load pandas.
    import math
    rows = [{k: (None if isinstance(v, float) and math.isnan(v) else (v.item() if hasattr(v, "item") else v))
             for k, v in r.items()} for r in df.to_dict("records")]
    (DEMO / "sessions.json").write_text(json.dumps(rows, separators=(",", ":")))
    # Profiles, linkage groups and events for these accounts, so the investigator
    # works on the deployed demo without the full warehouse.
    (DEMO / "mini").mkdir(exist_ok=True)
    con.execute("CREATE TEMP TABLE demo_ids AS SELECT DISTINCT account_id FROM read_parquet(?)",
                [str(DEMO / "sessions.parquet")])
    con.execute(f"""COPY (SELECT * FROM accounts WHERE component_id IN
        (SELECT component_id FROM accounts WHERE account_id IN (SELECT account_id FROM demo_ids)))
        TO '{DEMO / "mini" / "accounts.parquet"}' (FORMAT parquet, COMPRESSION zstd)""")
    con.execute(f"""COPY (SELECT * FROM events WHERE account_id IN (SELECT account_id FROM demo_ids))
        TO '{DEMO / "mini" / "events.parquet"}' (FORMAT parquet, COMPRESSION zstd)""")

    stats = {
        "chunks": len(out_chunks),
        "governing_chunks": len(gov),
        "distractor_chunks": len(dist),
        "sessions": int(len(df)),
        "with_transcript": int(df["transcript"].notna().sum()),
        "label_mix": {k: int(v) for k, v in df["label_decision"].value_counts().items()},
        "fraud": int(df["is_fraud"].sum()),
    }
    (DEMO / "manifest.json").write_text(json.dumps(stats, indent=2))
    return stats


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
