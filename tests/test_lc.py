"""LangChain layer: loaders, code tokeniser, retrievers, ask-the-repo."""
from shipgate.lc.loaders import CodeDocsLoader
from shipgate.lc.retriever import BM25, code_tokens, rrf


def test_code_tokens_split_identifiers_and_drop_filler():
    t = code_tokens("Where is looks_like_injection and partitionKey?")
    assert {"looks_like_injection", "injection", "partitionkey", "partition", "key"} <= set(t)
    assert "where" not in t and "is" not in t


def test_rrf_rewards_agreement():
    fused = dict(rrf([["a", "b", "c"], ["b", "a", "d"]]))
    assert fused["a"] == fused["b"] > fused["c"]


def test_bm25_prefers_the_defining_chunk():
    bm = BM25([code_tokens("def verify_chain(): pass"), code_tokens("the weather today")])
    s = bm.scores(code_tokens("verify chain"))
    assert s[0] > s[1] == 0


def test_code_loader_chunks_have_unique_line_addressed_ids():
    docs = list(CodeDocsLoader().lazy_load())
    ids = [d.id for d in docs]
    assert len(ids) == len(set(ids))
    d = next(d for d in docs if d.metadata["path"] == "shipgate/attest.py")
    lines = open("shipgate/attest.py").read().splitlines()
    first = d.page_content.splitlines()[0]
    assert lines[d.metadata["start_line"] - 1] == first


def test_ask_abstains_out_of_scope_and_cites_in_scope():
    from shipgate.ask import ask
    assert ask("how do we rotate TLS certificates on the load balancer")["abstained"]
    r = ask("where is the attestation hash chain verified")
    assert not r["abstained"] and r["citations"][0].startswith("shipgate/attest.py:")
