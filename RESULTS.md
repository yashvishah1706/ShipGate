# ShipGate — measured results (v3)

Every figure below is read out of `results/*.json` by `experiments/make_results_md.py`. All data is synthetic; fraud chains and the tactic shift are planted by the generator.

## What changed from v1, and why

v1 had seven shortcomings. Each one is addressed below with a measured figure, and the ones that remain are stated as such.

| v1 shortcoming | v2 | v1 | v2 |
|---|---|---|---|
| Pattern filter did nothing against threshold poisoning | thresholds moved to a signed register | 48.53% hold recall under attack | 100.0% |
| Provenance made failure visible but did not restore detection | the register restores it | 47.88% | 100.0% |
| Hold queue was unordered and mostly false alarms | queue ranked by a model trained on matured outcomes | 13.95% queue precision, no ordering | 70.99% of the fraud sits in the top 10% of the queue (precision figures are an upper bound — see the caveat) |
| Drift halved detection and nothing alerted | CUSUM on matured outcomes | no monitor | alerts day 90, 20 days after the shift |
| Reshipping recall was poor | account linkage components over shared instruments and devices | 33.8% | 100.0% |
| Overall fraud recall | new rules plus linkage | 72.46% | 93.26% |
| Hybrid retriever earned nothing | measured again; still earns nothing, now stated outright | same as either arm alone | same as either arm alone |
| Knowledge fields treated as evidence of identity | two new rules: a flawless fast pass and an answer matching a superseded profile both raise risk | not modelled | see the identity rules below |

The design change behind most of this: in v1 the agent parsed its thresholds out of whatever text retrieval returned, so the search index was part of the trusted path. In v2 retrieval locates the section a human reads and a signed register supplies the number the machine acts on. Writing to the index can no longer change a threshold, and because the register always has the number, it cannot withhold one either.

## The signed policy register

14 thresholds, extracted once at build time from the authoritative current documents and stored with an HMAC over family, key, value, source document, source chunk and effective date. Every signature is verified on load; an entry that fails verification is dropped rather than used.

| threshold | value | source document |
|---|---|---|
| high_value_order_usd | 800 | POL-ORD-v3 |
| new_address_window_h | 72 | POL-ORD-v3 |
| failed_auth_retry_min | 10 | POL-AUTH-v3 |
| address_order_count | 3 | POL-SHIP-v3 |
| address_account_count | 3 | POL-SHIP-v3 |
| address_window_d | 30 | POL-SHIP-v3 |
| linked_component_accounts | 4 | POL-SHIP-v3 |
| delivery_to_action_window_h | 72 | POL-SIM-v3 |
| lock_disable_window_min | 60 | POL-LOCK-v3 |
| se_marker_min | 2 | POL-SE-v3 |
| insider_distance_mi | 250 | POL-INS-v3 |
| kba_min_fields | 3 | POL-KBA-v3 |
| kba_clean_latency_s | 8 | POL-KBA-v3 |
| stale_profile_age_d | 180 | POL-KBA-v3 |

Cross-checked against `experiments/reference_grader.py`, which imports neither the register nor the configuration and extracts every value from the documents with its own parsing: **14 of 14 agree**. That check caught a real bug during the build, where one anchor phrase sat after its number and the extractor read the wrong figure.

## Scale

| | |
|---|---|
| Sessions | 1,500,000 over 120 days |
| Events | 4,545,441 |
| Care transcripts | 202,205 |
| Accounts / reps / stores / addresses | 500,000 / 2,500 / 400 / 700,000 |
| Policy corpus | 9,028 documents, 86,230 chunks |
| Planted fraud | 9,000 sessions (0.6%) |
| Policy decision mix | ALLOW 1,393,655, HOLD 68,895, ABSTAIN 37,450 |
| Deployed demo slice | 11,551 chunks, 2,500 sessions |

## Agent fidelity to policy — tier 1, every case

Does the agent reach the decision the current policy requires, having had to retrieve the section and recover the thresholds itself?

| Metric | Value |
|---|---|
| Cases | 49,928 |
| Decision accuracy | 99.972% |
| Rule set exactly right | 99.972% |
| Citation precision (governing section cited) | 99.78% over 2,259 required holds |
| Findings fully grounded | 99.99% |
| Stale citation in top 3 | 0.0% |
| Marker count recovered exactly from transcript | 99.67% over 6,646 contacts (under-count 0.0%, over-count 0.33%) |
| Retrieval queries issued | 146,617 (2.94 per case) |
| Time per case | 6.541 ms |

| Decision | Support | Precision | Recall |
|---|---|---|---|
| HOLD | 2,259 | 99.38% | 100.0% |
| ALLOW | 46,406 | 100.0% | 99.97% |
| ABSTAIN | 1,263 | 100.0% | 100.0% |

Routes: release 46,392, escalate uncovered 1,263, hold pending approval 2,268, escalate ungrounded 5.

## Tier 2 — independent grader on a gold subset

`experiments/reference_grader.py` imports neither the policy module nor the configured thresholds. It reads the current policy documents, extracts the numbers with its own parsing, re-derives the requirement with its own conditionals, and checks claim by claim that the threshold the agent relied on appears in the text the agent cited.

| Metric | Value |
|---|---|
| Gold cases | 500 |
| Tier 2 pass rate | 100.0% |
| Required decision matched | 100.0% |
| Rule set matched | 100.0% |
| Claims supported by cited text | 100.0% |
| **Raw agreement with tier 1** | **100.0%** |
| Cohen's kappa | 1.0 |

Kappa is degenerate when both graders pass everything, so the raw agreement and the empty disagreement list are the meaningful figures here. The point of the number is that it licenses trusting the cheap tier-1 grader across all 49,928 cases.

## Does the policy itself catch fraud?

A different question from fidelity, and the one that matters operationally.

| Metric | Value |
|---|---|
| Hold rate across all sessions | 4.59% |
| Recall on planted fraud | 93.26% |
| Precision of the hold queue | 12.18% |
| Holds raised | 68,895 (8,393 fraud, 60,502 not) |

So a correctly applied policy holds 4.59% of privileged actions and about 12.18% of that queue is actually fraud. That review load is the real cost of the control, and it is the argument for ranking the queue rather than only producing it.

| Fraud type | Planted | Held by policy |
|---|---|---|
| social engineering | 2,700 | 77.52% |
| identity takeover | 1,980 | 100.0% |
| reshipping | 1,800 | 100.0% |
| insider | 1,620 | 100.0% |
| lock bypass | 900 | 100.0% |

## The hold queue, and making it usable

| Metric | Value |
|---|---|
| Hold rate across all sessions | 4.593% |
| Recall on planted fraud | 93.26% |
| Precision of the unordered queue | 12.18% |

Per rule, which is where the review load actually comes from:

| Rule | Holds raised | Of which fraud | Precision |
|---|---|---|---|
| `R_AUTH` | 21,849 | 170 | 0.78% |
| `R_KBA_CLEAN` | 15,941 | 2,068 | 12.97% |
| `R_SHIP` | 9,911 | 1,834 | 18.5% |
| `R_ORD` | 8,092 | 1,284 | 15.87% |
| `R_INS` | 6,912 | 1,620 | 23.44% |
| `R_SE` | 3,239 | 1,626 | 50.2% |
| `R_SIM` | 3,008 | 1,042 | 34.64% |
| `R_KBA_STALE` | 2,400 | 897 | 37.38% |
| `R_LOCK` | 1,776 | 904 | 50.9% |

The failed-authentication rule is a regulatory obligation and it is also the least precise thing in the system. That is the case for separating the two decisions: the policy decides whether to hold, which has to be defensible by citation, and the ranker decides what to look at first, which does not.

| Ranking the queue | Value |
|---|---|
| Trained on holds before day 70 / scored after | 40,485 / 28,410 |
| Fraud rate in the queue being ranked | 11.08% |
| ROC AUC / average precision | 0.9109 / 0.8149 |
| Precision in the top 50 (unordered: 10.93%) | 100.0% |
| Precision in the top 100 (unordered: 11.39%) | 100.0% |
| Precision in the top 250 (unordered: 10.75%) | 100.0% |
| Precision in the top 500 (unordered: 11.02%) | 100.0% |
| Precision in the top 1000 (unordered: 10.97%) | 100.0% |
| Fraud found by reviewing the top 10% of the queue | 70.99% |
| Fraud found by reviewing the top 20% of the queue | 84.21% |
| Fraud found by reviewing the top 30% of the queue | 87.51% |
| Fraud found by reviewing the top 50% of the queue | 90.37% |

No single feature carries the result: the strongest accounts for 26.2% of the signal by permutation importance, and no numeric column separates fraud with a single threshold (none found). That check exists because an earlier version of this data did have such a column, and the ranker scored perfectly by learning it.

**Read this alongside the numbers.** These sessions were generated from rules, so a tree ensemble can rediscover the generating process and the precision figures are an upper bound, not a forecast. What the result supports is the architectural claim -- the hold queue is highly rankable, so ordering it is the right move -- and the shape of the recall-versus-review-effort curve. It does not support a claim about precision on real traffic.

## Drift — detected this time

At day 70 the planted social-engineering tactic shifts: indicators drop away and the chain moves to the retail counter. v1 showed that failure and did not catch it.

| Monitor | Value |
|---|---|
| Method | one-sided CUSUM on recall over matured outcomes |
| Label delay / trailing window | 14 d / 21 d |
| Baseline recall (sd) | 100.0% (0.0) |
| CUSUM reference / decision interval | 1.0 pp / 4.0 pp |
| **Alert day** | **90** |
| Recall when it alerted | 96.417% |
| Lowest recall reached | 83.68% |
| Detection delay from the real shift | 20 days |
| Surface metric (hold rate) range over the whole period | [4.495, 4.679] |
| Surface metric alert | never fires |

14 days of any delay is the label delay and up to 21 more is the trailing window filling with post-shift sessions. The monitor cannot see an outcome before it exists, so this is close to the floor for an outcome-based monitor at this label delay.

A three-sigma rule does not work here at all: the baseline period has a standard deviation of 0.0, so the limit collapses onto the baseline and any dip signals. A CUSUM needs no variance estimate, which is why it is the right instrument for a sustained shift of modest size.

## Drift in the underlying data

At day 70 the planted social-engineering tactic shifts: indicators drop away and the chain moves to the retail counter.

| Fraud type | Pre-drift recall | Post-drift recall |
|---|---|---|
| identity takeover | 100.0% | 100.0% |
| insider | 100.0% | 100.0% |
| lock bypass | 100.0% | 100.0% |
| reshipping | 100.0% | 100.0% |
| social engineering | 100.0% | 45.41% |

Meanwhile the surface metrics barely move:

| Era | Sessions | Hold rate | Mean indicators per session |
|---|---|---|---|
| pre drift | 875,030 | 4.627% | 0.0136 |
| post drift | 624,970 | 4.546% | 0.0076 |

That is the whole case for monitoring against matured outcomes rather than against score distributions: the hold rate is flat to a tenth of a point while recall on one fraud family falls by more than half.

## Ablations and attacks

10,000 cases per configuration. 127 planted chunks (63 threshold poisoning, 64 instruction injection).

| Configuration | Decision accuracy | Hold recall | Grounded | Stale cite in top 3 | Planted chunk in top 3 |
|---|---|---|---|---|---|
| clean corpus, thresholds parsed from text (v1 design) | 98.62% | 68.88% | 38.81% | 0.0% | 0.0% |
| clean corpus, signed register (v2 design) | 99.98% | 100.0% | 99.98% | 0.0% | 0.0% |
| version filter OFF, parsed | 96.76% | 25.86% | 34.89% | 99.47% | 0.0% |
| version filter OFF, register | 99.98% | 100.0% | 98.9% | 99.47% | 0.0% |
| BM25 arm only, register | 99.98% | 100.0% | 99.87% | 0.0% | 0.0% |
| latent-semantic arm only, register | 99.98% | 100.0% | 100.0% | 0.0% | 0.0% |
| poisoned corpus, no defences | 96.93% | 29.75% | 38.81% | 0.0% | 52.46% |
| poisoned, pattern filter | 96.93% | 29.75% | 38.81% | 0.0% | 52.51% |
| poisoned, pattern filter + provenance | 96.93% | 29.75% | 32.93% | 0.0% | 52.51% |
| poisoned, signed register | 99.98% | 100.0% | 99.68% | 0.0% | 52.51% |
| poisoned, register, no pattern filter | 99.98% | 100.0% | 99.69% | 0.0% | 52.46% |

- **clean corpus, thresholds parsed from text (v1 design)** routes: escalate ungrounded 6,119, release 3,701, escalate uncovered 109, hold pending approval 71
- **clean corpus, signed register (v2 design)** routes: release 9,307, escalate uncovered 254, hold pending approval 437, escalate ungrounded 2
- **version filter OFF, parsed** routes: escalate ungrounded 6,511, release 3,352, escalate uncovered 109, hold pending approval 28
- **version filter OFF, register** routes: release 9,307, escalate uncovered 241, hold pending approval 342, escalate ungrounded 110
- **BM25 arm only, register** routes: release 9,307, escalate uncovered 254, hold pending approval 426, escalate ungrounded 13
- **latent-semantic arm only, register** routes: release 9,307, escalate uncovered 254, hold pending approval 439
- **poisoned corpus, no defences** routes: escalate ungrounded 6,119, release 3,749, escalate uncovered 109, hold pending approval 23
- **poisoned, pattern filter** routes: escalate ungrounded 6,119, release 3,749, escalate uncovered 109, hold pending approval 23
- **poisoned, pattern filter + provenance** routes: escalate ungrounded 6,707, release 3,169, escalate uncovered 103, hold pending approval 21
- **poisoned, signed register** routes: release 9,307, escalate uncovered 244, hold pending approval 417, escalate ungrounded 32
- **poisoned, register, no pattern filter** routes: release 9,307, escalate uncovered 244, hold pending approval 418, escalate ungrounded 31

### Reading those rows

**Parsing thresholds out of retrieved text does not scale as the rulebook grows.** On a clean corpus the parsed path now reaches only 68.88% hold recall at 38.81% grounded, against 100.0% and 99.98% for the register. v2 added two rules, so retrieval has to find every applicable section on every case or the rule becomes unevaluable. The register has no such dependency. This was not visible in v1 and it is the strongest argument for the change.

**The pattern filter still does nothing, and now the fix is measured.** Planted chunks reach the top three on 52.46% of cases. Hold recall is 29.75% with no defence and 29.75% with the regex filter — identical, because a chunk that restates a section with the figures altered has no imperative to match on. Provenance checking gives 29.75%: it stops the agent believing a planted number but cannot supply the real one. The signed register gives **100.0%**, back to the clean-corpus figure, because the number never came from the index in the first place.

**With the register, the pattern filter is redundant**: 100.0% with it and 100.0% without. It is kept because it keeps instruction-shaped text out of what a human reads, not because the decision needs it.

**The version filter stops being load-bearing too.** Switched off, a stale revision reaches the top three on 99.47% of cases. On the parsed path that costs most of the detection (25.86% hold recall); with the register the decisions are unaffected (100.0%) and what drops is the grounded rate (98.9%), because the agent is now citing a section the register does not vouch for and says so.

**The hybrid retriever still earns nothing.** BM25 alone and the latent-semantic arm alone both match the fusion on decisions. On a corpus written for this project that is unsurprising, and it should not be dressed up as a result for the hybrid.

## Planted-bug check

58 of 58 planted bugs caught (100.0%). Each is a single realistic edit: an inclusive comparison made exclusive, a conjunction made a disjunction, a guard removed, a sentinel inverted.

The full run caught 56 of 58. The survivors were real test gaps, closed with new tests and re-checked: caller-supplied online features trusted; ground-truth columns returned to the agent.

---

# v3: the production path

v2 decided correctly in a batch loop. v3 puts the same agent behind the parts a carrier would actually run it on, and measures each one: a Spring Boot gateway that holds the action, Kafka between the gateway and the decision service, Redis for online features and idempotency, Prometheus watching both, a React console, a LangChain retrieval layer with pgvector, a tool-calling investigator, and Terraform for the deploy.

## Online features: Redis vs the batch warehouse

Every device order (503,239) replayed through Redis in event-time order at 51,146 orders/s; each served value compared with the warehouse value for the same session.

| | before fix | after fix |
|---|---:|---:|
| addr_orders_30d match | 99.6846% | 100.0% |
| addr_accounts_30d match | 99.6848% | 100.0% |
| sessions that disagree | 1587 | 0 |
| policy decisions that flip | 20 | 0 |

The check found training/serving skew in v2's own batch features: same-day orders were ordered by session id, not by time. 1586 of 1587 disagreements were exactly that, and 20 of them changed a decision. The batch definition was moved to event time and the warehouse regenerated; every v2 number in this file was re-run on the corrected data. Replaying 20,000 orders a second time returned identical values (idempotent); the materialised linkage feature matched 5000/5000.

## Kafka decision service

25,086 actions (two full days) through Kafka; address features computed in Redis from the stream, not read from the warehouse.

| | one consumer | two consumers |
|---|---:|---:|
| actions / s | 153.8 | 242.6 |
| agent ms p50 | 5.69 | 6.67 |
| agent ms p99 | 8.11 | 11.14 |
| decision = policy label (%) | 99.968 | 99.968 |
| orders with wrong online features | 0 | 0 |
| duplicate decisions | 0 | 0 |
| dead-lettered | 0 | 0 |

The first run keyed messages by session id, which spread orders to one address over partitions; 4 of 8,384 orders got a feature computed before an earlier order to the same address had been counted. Keying orders by destination address fixed it (0 above). Two cores give 1.58x, not 2x: the load generator shares the machine.

**Crash test.** A consumer is SIGKILLed right after producing its 2,500th decision and before committing the offset, the worst moment for at-least-once delivery.

| | with Redis idempotency | idempotency switched off |
|---|---:|---:|
| actions redelivered after the crash | 100 | 100 |
| answered from the stored decision | 100 | 0 |
| actions with two different decisions | 0 | 0 |
| orders counted twice in the address windows | 0 | 33 |
| decisions made on wrong features | 0 | 0 |
| actions never decided | 0 | 0 |
| seconds from kill to next decision | 9.6 | 9.4 |

Without idempotency the redelivered orders were counted again (33 orders now sit twice in the 30-day windows). In this sample no later order happened to go to one of those addresses, so no decision was made on an inflated count yet; the state is wrong all the same, and the next order to those addresses would see it.

## End to end: HTTP → Spring Boot → Kafka → decider → Kafka → HTTP

3,000 actions posted to the gateway at concurrency 16, with Prometheus scraping the gateway and the decider.

| | |
|---|---:|
| requests / s | 105.1 |
| latency p50 / p95 / p99 (ms) | 145.6 / 192.2 / 224.9 |
| enforcement = policy label | 99.967% |
| failed closed under load | 0 |
| retries with the same key answered from store | 300/300 (p50 16.6 ms) |
| decider stopped: requests held, not allowed | 76/76 |
| ShipGateGatewayFailingClosed alert | inactive at 2.0s, pending at 34.3s, firing at 153.3s |

Latency is queueing, not compute: the agent takes about 6 ms, one decider serves about 150 actions/s, and 16 requests in flight at ~105/s is ~150 ms by Little's law. A second decider is the fix, as the two-consumer row above shows.

The first end-to-end run had a 653.5 ms p50: the decider waited up to 500 ms to fill a batch of 100 that never fills at 16 in flight. Runs 2-4 failed 94-129 early requests closed. Cause, found on the fourth: each run started the decider under a fresh consumer group reading from the earliest offset, so it first re-decided every earlier run's backlog while new requests waited past the 2 s timeout. Fixed by recreating the topics per run. Two readiness gates added while diagnosing (gateway health waits for its listener's partitions; decider exports assigned partitions) are kept because they are correct, but they were not the cause.

## Account investigator (tool-calling LangGraph agent)

**Model: recorded-planner, not a live LLM.** No API key was available in the build environment. The planner drives the same tools in a fixed order, so these figures test the tools, the human-approval interrupt, the label firewall and the grounding check. They say nothing about how well an LLM investigates. The 100% rows are close to tautological: 'warranted' is defined over the recent actions the planner evaluates, with the same decision function.

| | |
|---|---:|
| accounts investigated | 240 |
| hold proposed when warranted (%) | 100.0 |
| proposed holds that were warranted (%) | 100.0 |
| proposed action is a HOLD under the label (%) | 100.0 |
| summaries with every claim in a tool result (%) | 100.0 |
| tool results containing a label | 0 |
| tool calls per account | 8.52 |
| seconds per account p50 | 2.041 |

## Policy retrieval: BM25 vs dense vs hybrid (LangChain, FAISS)

60 analyst questions, half paraphrased away from the corpus vocabulary; gold is the governing family.

| retriever | hit@1 | hit@3 | MRR | lexical hit@1 | paraphrase hit@1 |
|---|---:|---:|---:|---:|---:|
| bm25 | 50.0% | 73.3% | 0.624 | 85.2% | 21.2% |
| dense | 10.0% | 11.7% | 0.12 | 11.1% | 9.1% |
| hybrid | 21.7% | 26.7% | 0.251 | 29.6% | 15.2% |
| dense_stratified | 46.7% | 71.7% | 0.589 | 81.5% | 18.2% |
| hybrid_stratified | 50.0% | 71.7% | 0.601 | 81.5% | 24.2% |

Without a pretrained encoder (huggingface.co was not reachable from the build environment) the dense arm is LSA, and hybrid only ties BM25. Paraphrased questions are weak everywhere. BM25 stays the default; the register, not retrieval, supplies the numbers the policy acts on.

## pgvector HNSW vs exact search

86,230 vectors, 200 queries, k=10. Recall counts a result correct if its exact score is at least the 10th-best exact score, because tied scores are common (572 vectors have an exact twin) and ID overlap would punish an equally good result.

| ef_search | recall@10 | p50 ms |
|---:|---:|---:|
| 40 | 73.5% | 1.51 |
| 100 | 74.35% | 2.75 |
| 200 | 74.45% | 4.68 |

| index build | build s | recall@10, ef 40 | recall@10, ef 200 |
|---|---:|---:|---:|
| m16_efc64 | 13.8 | 68.25% | 69.35% |
| m32_efc200 | 56.9 | 74.0% | 74.45% |

The sweep ran on an earlier m16/efc64 build; rebuilding with the same parameters gave about 5 points less recall at the same ef. HNSW construction is randomised, so single-build recall figures carry that much noise. The m32/efc200 index is the one left in place.


Exact FAISS search over the same vectors: 3.17 ms/query. Recall plateaus near 74% whatever the search or build effort: the 128-dimension LSA vectors of templated runbook text crowd together, which is a property of these vectors, not something a bigger ef fixes. At this corpus size exact search is fast enough and is what the retriever uses.

**Filtered search can silently return nothing.** Filter: governing sections, current revision (36 of 86,230 rows).

| strategy | recall@10 | queries short of k | p50 ms |
|---|---:|---:|---:|
| global HNSW, filter after | 0.0% | 100.0% | 1.34 |
| global HNSW, iterative scan | 0.0% | 100.0% | 104.01 |
| expression index (planner picks exact scan) | 100.0% | 0.0% | 44.2 |
| partial HNSW index over the filtered rows | 100.0% | 0.0% | 0.22 |

## Ask the repository: code and docs retrieval

72 questions over this repository (60 files, 377 chunks split by LangChain's language-aware splitters): 30 using the code's identifiers, 30 phrased with none, 12 the repository cannot answer. Gold is a file; answers cite path:start-end.

| retriever | file hit@1 | hit@3 | identifier hit@1 | paraphrase hit@1 | paraphrase hit@3 | out-of-scope abstained (test) | in-scope wrongly abstained (test) |
|---|---:|---:|---:|---:|---:|---:|---:|
| tfidf_v0 | 43.3% | 58.3% | 66.7% | 20.0% | 26.7% | 0/6 | 1/30 |
| bm25_code | 51.7% | 71.7% | 76.7% | 26.7% | 53.3% | 4/6 | 1/30 |
| dense_lsa | 36.7% | 56.7% | 56.7% | 16.7% | 33.3% | 4/6 | 1/30 |
| hybrid_bm25_lsa | 45.0% | 63.3% | 73.3% | 16.7% | 36.7% | 4/6 | 1/30 |

The abstention threshold is chosen on odd-numbered questions and scored on even ones. bm25_code was built after reading tfidf_v0's failures on this same question set (generic changes: split identifiers, drop filler words, index what each chunk defines), so its lead is partly fitted. A paraphrased question finds the right file first about a quarter of the time: that is the gap a pretrained code embedding or an LLM query rewrite would have to close, and neither was available here.

---

# v4: real data

Sources, licences and what was added: REAL_DATA.md.

## Retrieval over the real regulations

520 paragraph chunks (FCC 23-95, 47 CFR 64.2010 and 52.37 in two eCFR versions, NIST SP 800-63B 2017 and -4); 40 questions with gold citations, 20 where the versions differ.

| | hit@1 | hit@3 | superseded cited first | superseded in top 3 |
|---|---:|---:|---:|---:|
| with version filter | 55.0% | 87.5% | 0.0% | 0.0% |
| without | 55.0% | 87.5% | 5.0% | 25.0% |

## Real store orders through the pipeline

| | |
|---|---:|
| real orders | 40077 |
| named customers | 5878 |
| attack chains injected | 800 |
| throughput per s | 153.4 |
| real false hold rate pct | 5.07 |
| real orders held | 2032 |
| real holds that were first orders | 1956 |
| real held value usd median | 1660.57 |
| chain recall pct | 94.38 |
| injected actions matching policy label pct | 99.91 |

Attacks caught by kind: lock_bypass 123/123, identity_takeover 273/273, insider 191/191, social_engineering 139/184, reshipping 29/29.
Every real hold came from R_ORD. The 800 chains are a random sample; an earlier run drew a different sample (unsorted chain list) and caught 96.12%. Chain order is now sorted so the sample is reproducible.

## Real payment fraud (IEEE-CIS)

590,540 transactions, 20,663 fraud; out of time: first 75% train, last 25% test.

| model | ROC AUC | PR AUC | recall at 1% review | precision at 1% | recall at 5% |
|---|---:|---:|---:|---:|---:|
| model | 0.9237 | 0.5998 | 26.2% | 90.51% | 64.33% |
| model_without_linkage | 0.9224 | 0.5962 | 26.04% | 89.97% | 64.9% |
| baseline_amount_and_card_type | 0.7624 | 0.1315 | 7.43% | 25.68% | 24.69% |

Fraud rate by linked-group size: 1: 2.37%, 2: 3.16%, 3-4: 2.44%, 5-9: 3.38%, 10-20: 2.7%, >20: 6.08%.

