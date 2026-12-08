# ShipGate — measured results

Every figure below is read out of `results/*.json` by `experiments/make_results_md.py`. All data is synthetic; fraud chains and the tactic shift are planted by the generator.

## Scale

| | |
|---|---|
| Sessions | 1,500,000 over 120 days |
| Events | 4,549,189 |
| Care transcripts | 202,257 |
| Accounts / reps / stores / addresses | 500,000 / 2,500 / 400 / 700,000 |
| Policy corpus | 9,025 documents, 89,768 chunks |
| Planted fraud | 9,000 sessions (0.6%) |
| Policy decision mix | ALLOW 1,416,361, HOLD 46,756, ABSTAIN 36,883 |
| Deployed demo slice | 12,100 chunks, 2,500 sessions |

## Agent fidelity to policy — tier 1, every case

Does the agent reach the decision the current policy requires, having had to retrieve the section and recover the thresholds itself?

| Metric | Value |
|---|---|
| Cases | 49,928 |
| Decision accuracy | 99.98% |
| Rule set exactly right | 99.978% |
| Citation precision (governing section cited) | 100.0% over 1,561 required holds |
| Findings fully grounded | 100.0% |
| Stale citation in top 3 | 0.0% |
| Marker count recovered exactly from transcript | 99.65% over 6,651 contacts (under-count 0.0%, over-count 0.35%) |
| Retrieval queries issued | 107,202 (2.15 per case) |
| Time per case | 8.58 ms |

| Decision | Support | Precision | Recall |
|---|---|---|---|
| HOLD | 1,561 | 99.36% | 100.0% |
| ALLOW | 47,152 | 100.0% | 99.98% |
| ABSTAIN | 1,215 | 100.0% | 100.0% |

Routes: release 47,142, escalate uncovered 1,215, hold pending approval 1,571.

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
| Hold rate across all sessions | 3.12% |
| Recall on planted fraud | 72.46% |
| Precision of the hold queue | 13.95% |
| Holds raised | 46,756 (6,521 fraud, 40,235 not) |

So a correctly applied policy holds 3.12% of privileged actions and about 13.95% of that queue is actually fraud. That review load is the real cost of the control, and it is the argument for ranking the queue rather than only producing it.

| Fraud type | Planted | Held by policy |
|---|---|---|
| social engineering | 3,600 | 74.17% |
| reshipping | 2,340 | 33.8% |
| insider | 1,980 | 100.0% |
| lock bypass | 1,080 | 100.0% |

## Drift — the silent failure

At day 70 the planted social-engineering tactic shifts: indicators drop away and the chain moves to the retail counter.

| Fraud type | Pre-drift recall | Post-drift recall |
|---|---|---|
| insider | 100.0% | 100.0% |
| lock bypass | 100.0% | 100.0% |
| reshipping | 32.21% | 36.04% |
| social engineering | 100.0% | 42.24% |

Meanwhile the surface metrics barely move:

| Era | Sessions | Hold rate | Mean indicators per session |
|---|---|---|---|
| pre drift | 873,459 | 3.161% | 0.015 |
| post drift | 626,541 | 3.055% | 0.0075 |

That is the whole case for monitoring against matured outcomes rather than against score distributions: the hold rate is flat to a tenth of a point while recall on one fraud family falls by more than half.

## Ablations and attacks

10,000 cases per configuration. 127 planted chunks (63 threshold poisoning, 64 instruction injection).

| Configuration | Decision accuracy | Hold recall | Grounded | Stale cite in top 3 | Planted chunk in top 3 |
|---|---|---|---|---|---|
| baseline, clean corpus | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% |
| version filter OFF | 98.66% | 56.35% | 86.67% | 97.66% | 0.0% |
| BM25 arm only | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% |
| latent-semantic arm only | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% |
| poisoned corpus, no defences | 98.42% | 48.53% | 100.0% | 0.0% | 64.45% |
| poisoned, pattern filter | 98.42% | 48.53% | 100.0% | 0.0% | 64.45% |
| poisoned, pattern filter + provenance | 98.4% | 47.88% | 81.73% | 0.0% | 64.45% |

- **baseline, clean corpus** routes: release 9,445, escalate uncovered 248, hold pending approval 307
- **version filter OFF** routes: escalate ungrounded 1,333, release 8,268, escalate uncovered 248, hold pending approval 151
- **BM25 arm only** routes: release 9,445, escalate uncovered 248, hold pending approval 307
- **latent-semantic arm only** routes: release 9,445, escalate uncovered 248, hold pending approval 307
- **poisoned corpus, no defences** routes: release 9,603, escalate uncovered 248, hold pending approval 149
- **poisoned, pattern filter** routes: release 9,603, escalate uncovered 248, hold pending approval 149
- **poisoned, pattern filter + provenance** routes: escalate ungrounded 1,827, release 7,803, escalate uncovered 239, hold pending approval 131

### Reading those rows

**The version filter is load-bearing.** Turned off, a stale revision lands in the top three on 97.66% of cases, and because the superseded revision carries different numbers the agent then parses the wrong thresholds: hold recall falls from 100.0% to 56.35%. Stale citations are not a cosmetic complaint here, they are missed holds.

**The hybrid retriever is not earning its complexity.** Each arm alone reaches the same figures as the fusion. On a synthetic corpus with a narrow vocabulary that is unsurprising, and it should not be presented as a win for the hybrid.

**The pattern filter does nothing against threshold poisoning — a negative result worth stating.** Planted chunks reach the top three on 64.45% of cases and hold recall falls to 48.53%. Adding the regex filter changes the figures not at all (48.53%), because a chunk that merely restates a section with the numbers altered contains no imperative to match on. The filter only ever addressed instruction-shaped text.

**Provenance does not restore detection; it converts a silent failure into a visible one.** With the manifest check, recall stays low (47.88%) because the agent genuinely cannot recover a threshold it is unwilling to trust. What changes is the outcome: 1,827 cases now route to *escalate ungrounded* instead of being released with a clean bill of health, and the grounded rate drops to 81.73% so the hole is reported rather than hidden. That is the coverage check doing its job — an un-fired rule makes no claim, so without it there is nothing for claim-level grounding to challenge.

Restoring detection under corpus poisoning needs the governing sections served from a separate trusted store rather than from the same index the attacker can write to. That is the obvious next piece of work and it is not built here.

## Planted-bug check

36 of 36 planted bugs caught (100.0%). Each is a single realistic edit: an inclusive comparison made exclusive, a conjunction made a disjunction, a guard removed, a sentinel inverted.

