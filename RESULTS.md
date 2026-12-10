# ShipGate — measured results (v2)

Every figure below is read out of `results/*.json` by `experiments/make_results_md.py`. All data is synthetic; fraud chains and the tactic shift are planted by the generator.

## What changed from v1, and why

v1 had seven shortcomings. Each one is addressed below with a measured figure, and the ones that remain are stated as such.

| v1 shortcoming | v2 | v1 | v2 |
|---|---|---|---|
| Pattern filter did nothing against threshold poisoning | thresholds moved to a signed register | 48.53% hold recall under attack | 100.0% |
| Provenance made failure visible but did not restore detection | the register restores it | 47.88% | 100.0% |
| Hold queue was unordered and mostly false alarms | queue ranked by a model trained on matured outcomes | 13.95% queue precision, no ordering | 70.86% of the fraud sits in the top 10% of the queue (precision figures are an upper bound — see the caveat) |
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
| Policy decision mix | ALLOW 1,393,651, HOLD 68,899, ABSTAIN 37,450 |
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
| Time per case | 7.341 ms |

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
| Holds raised | 68,899 (8,393 fraud, 60,506 not) |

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
| `R_SHIP` | 9,914 | 1,833 | 18.49% |
| `R_ORD` | 8,092 | 1,284 | 15.87% |
| `R_INS` | 6,912 | 1,620 | 23.44% |
| `R_SE` | 3,239 | 1,626 | 50.2% |
| `R_SIM` | 3,008 | 1,042 | 34.64% |
| `R_KBA_STALE` | 2,400 | 897 | 37.38% |
| `R_LOCK` | 1,776 | 904 | 50.9% |

The failed-authentication rule is a regulatory obligation and it is also the least precise thing in the system. That is the case for separating the two decisions: the policy decides whether to hold, which has to be defensible by citation, and the ranker decides what to look at first, which does not.

| Ranking the queue | Value |
|---|---|
| Trained on holds before day 70 / scored after | 40,486 / 28,413 |
| Fraud rate in the queue being ranked | 11.08% |
| ROC AUC / average precision | 0.9175 / 0.8172 |
| Precision in the top 50 (unordered: 10.83%) | 100.0% |
| Precision in the top 100 (unordered: 10.55%) | 100.0% |
| Precision in the top 250 (unordered: 11.03%) | 100.0% |
| Precision in the top 500 (unordered: 11.0%) | 100.0% |
| Precision in the top 1000 (unordered: 10.98%) | 100.0% |
| Fraud found by reviewing the top 10% of the queue | 70.86% |
| Fraud found by reviewing the top 20% of the queue | 84.33% |
| Fraud found by reviewing the top 30% of the queue | 86.84% |
| Fraud found by reviewing the top 50% of the queue | 92.98% |

No single feature carries the result: the strongest accounts for 27.0% of the signal by permutation importance, and no numeric column separates fraud with a single threshold (none found). That check exists because an earlier version of this data did have such a column, and the ranker scored perfectly by learning it.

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

52 of 52 planted bugs caught (100.0%). Each is a single realistic edit: an inclusive comparison made exclusive, a conjunction made a disjunction, a guard removed, a sentinel inverted.

