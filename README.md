# ShipGate (v4)

A hold-and-attest control for SIM change, port-out and device-order fraud, built
the way a carrier would run it: a gateway the store calls before it ships a phone
or moves a number, a streaming decision service behind it, and an analyst console
on top.

```
store / care / app
      │  POST /v1/actions  (Idempotency-Key)
      ▼
Spring Boot gateway ──► Kafka: privileged-actions ──► Python decision service
  holds the action          (keyed by destination      │  Redis: online features,
  until a decision;          address for orders)       │         idempotency
  no answer in 2 s =                                   │  LangGraph agent:
  held, never allowed                                  │  retrieve → read transcript →
      ▲                                                │  signed thresholds → decide →
      └──────────── Kafka: decisions ◄─────────────────┘  verify grounding
Prometheus scrapes both; alert rules unit-tested with promtool.
FastAPI + React/TypeScript console: review queue, attestation chain,
tool-calling account investigator (human approval before any hold).
```

v1 decided in a batch loop. v2 fixed what v1's own measurements exposed (signed
threshold register, linkage, drift monitor). **v3 builds the production path and
measures every piece of it**; building it found three real defects, described
below with before/after numbers.

**What is real and what is not.** The regulations, the FCC complaints, the store
orders and the card transactions are real public data (see REAL_DATA.md). Carrier
customer accounts, SIM changes, call transcripts and employees are test data: no
carrier publishes them, by law. The fraud chains and the mid-stream tactic shift
are planted by the generator. Nothing is deployed against a real carrier system.


## v4: real data, and a console to show it

v4 tests ShipGate against public real data and replaces the console. Details and licences are in
[REAL_DATA.md](REAL_DATA.md).

**Real regulations as the knowledge base.** The FCC's 98-page SIM-swap order (124 paragraphs), the
federal rules it wrote (47 CFR 64.2010 and 52.37) in their 2025 and 2026 eCFR versions, and NIST's
identity guidance (2025 current, 2017 superseded). Every decision now quotes the paragraph of the law
behind it, and lists what the law requires for that kind of action whatever the decision (notify
the customer before a SIM change, keep the record three years). On 40 questions with gold citations,
the right paragraph is first 55.0% of the time and in the top three
87.5%. Without the version filter, out-of-date text reaches the top
three on 25.0% of the questions where the versions
differ; with it, 0.0%.

**Real order traffic.** 40,077 real orders from a UK online store went through Kafka, Redis
and the agent at 153/s with 800 attack chains mixed in.
94.38% of the attacks were held. **5.07% of honest orders were
held too**, all by one rule (an expensive order to an address added that day), almost all on a
customer's first order: this store sells wholesale, and a threshold set for phone orders does not fit it.

**Real payment fraud.** On 590,540 IEEE-CIS transactions (20,663 fraud), a LightGBM model
trained on the first 75% of the timeline scores ROC AUC 0.9237 on the last 25%. Reviewing 1%
of traffic catches 26.2% of fraud at 90.51%
precision; reviewing 5% catches 64.33%. Real linked groups of more
than 20 card holders carry 6.08% fraud against
2.37% for a lone card, but adding group size
to the model barely moves it (0.9224 to 0.9237).

**Real complaints.** 173,590 FCC phone complaints, 2014 to 2026-12-10: number-portability complaints
so far in 2026 are 15,123, against
8,826 in all of 2025.

**The console** (React + TypeScript): a live switchboard replaying the real-order run, the review queue
with the law under each decision, the investigator, "ask the rules" with the 2025-vs-2026 changes side
by side and a countdown to the Dec 17 compliance date, a 3D view of real linked card holders, the
real-data results, and the proof page.

**Run it on a Mac:** `./run_mac.sh` (console and API), or `./run_mac.sh --full` for the whole stack
with Docker Desktop.

---

## 3D presentation

An interactive 3D tour of the project lives in [`presentation/`](presentation/). The running site serves it at **`/presentation/`** (live: https://shipgate-339k.onrender.com/presentation/). Arrow keys or scroll move between the 10 chapters; drag to spin the scene.

## The stack, and what each piece does here

Every technology below is load-bearing: remove it and a measured property in
[RESULTS.md](RESULTS.md) breaks.

| Piece | Where | Its job | Measured |
|---|---|---|---|
| **LangGraph** | `shipgate/agent.py`, `shipgate/investigator.py` | the decision graph; the tool-calling investigator with an `interrupt()` before any hold | decisions match the policy on ~50k cases; no hold without approval (tested) |
| **LangChain** | `shipgate/lc/` | document loaders, language-aware code splitters, `Embeddings`, FAISS and PGVector stores, a `BaseRetriever` with RRF fusion, `ChatAnthropic` when a key is set | retrieval benchmarks below |
| **RAG over policy** | `shipgate/retrieval.py`, `shipgate/register.py` | retrieval finds the section a human reads; the HMAC-signed register supplies the numbers the policy acts on | 100% hold recall under threshold poisoning vs 29.75% without the register |
| **RAG over code and docs** | `shipgate/ask.py`, `benchmarks/run_code_retrieval.py` | "ask the repository": answers cite `path:start-end`, or say the repo does not cover it | 72-question benchmark incl. 12 unanswerable |
| **pgvector** | `shipgate/lc/pgstore.py` | 86,230 vectors in Postgres with HNSW | recall and the filtered-search failure below |
| **Kafka** | `shipgate/online/service.py` | carries actions to the decider and decisions back; at-least-once, commit after produce | 0 lost, 0 conflicting decisions through a SIGKILL |
| **Redis** | `shipgate/online/featurestore.py` | event-time 30-day address counters (atomic Lua), linkage sizes, decision idempotency | 100% parity with the warehouse on 503,239 orders |
| **Spring Boot** | `gateway/` (Java 21) | the enforcement point: idempotency, fail-closed, Micrometer metrics | 5 JUnit integration tests against real Kafka and Redis |
| **Prometheus** | `deploy/prometheus/` | scrapes gateway and decider; recording rules; 6 alerts | rules unit-tested with `promtool test rules`; fail-closed alert fired live |
| **React + TypeScript** | `console/` (Vite, strict TS) | review queue, evidence, citations, approve/release, attestation chain, investigator | `tsc --noEmit` clean, Vitest |
| **Terraform** | `deploy/terraform/` | Render web service, worker, gateway, Redis, Postgres as code | `fmt -check` only; see limits |
| **DuckDB + Parquet** | `shipgate/features.py` | the 1.5M-session warehouse | |
| **FastAPI** | `shipgate/api.py` | console API, investigator endpoints, `/metrics` | |

---

## Why it is built this way

Three facts shaped the design.

1. **Knowledge-based verification no longer proves identity, for these
   customers specifically.** In February 2026 the 2024 AT&T breach data returned
   as a merged, enriched dataset: roughly 176 million records, with up to 148
   million Social Security numbers fully decrypted from previously encrypted
   fields, more than 133 million names and street addresses, dates of birth for
   around 75 million people, and more than 131 million email addresses, built by
   cross-referencing the AT&T breaches with Snowflake and other exposures. One
   analysis of the 2025 repackaging put it plainly: with unencrypted SSN, date of
   birth, contact and address data openly traded and no password needed, legacy
   authentication systems crumble.

   So a correct answer to a knowledge field demonstrates possession of that
   record and nothing more. Two rules follow, and the first inverts the usual
   logic:

   - **A flawless, fast pass raises risk.** An account holder working from memory
     hesitates and gets a field wrong. Someone reading from a consolidated record
     does neither. The absence of friction is the signal.
   - **The record is frozen in time.** An answer matching profile data superseded
     more than 180 days ago, where the current profile says otherwise, is a tell.
     The account holder knows they moved; the dataset does not.

   Both are grounded in the obligation to review authentication methods and
   withdraw any found ineffective.

2. **The attacker is often authorised.** In September 2026 a former AT&T retail
   employee in Portland was sentenced to 16 months for selling SIM swaps to a
   hacker who then drained customer bank accounts using intercepted reset codes.
   Because he had legitimate access, each individual action sat inside his normal
   permissions and account-level monitoring had nothing to flag.
3. **When it is not an insider, it is the customer being turned into one.** The
   current scam impersonates the carrier's loyalty department and has the victim
   read back the one-time code; in some cases the victim orders the handset
   themselves and forwards it on. That is the digital store, the warehouse, the
   delivery and the SIM swap in one chain.
4. **There is a compliance date.** The FCC's SIM swap and port-out rules
   (FCC 23-95) carry compliance dates of 17 December 2026 for SIM changes
   (47 CFR 64.2010(h)) and 18 December 2026 for number ports (47 CFR 52.37).
   Among other things they require secure authentication before a SIM change,
   a process for responding to failed authentication attempts, safeguards
   stopping customer-facing employees reaching CPNI before authentication,
   immediate customer notification, a free account lock, and prompt
   investigation with documentation provided to the customer.

So the useful artefact is not a chatbot over a policy PDF. It is a control that
can state, per action, whether the required verification happened and which
clause says so — and that watches the operator, not just the account.

### The chain it is built to catch

```
access obtained      insider credential, or an engineered customer
      |
device ordered       digital store, credit check passes
      |
package reshipped    valid residential address, address checks pass
      |
number moved         authorised session, looks routine
      |
codes intercepted    loss lands outside the carrier
```

Each middle step clears its own gate. Only the chain is the fraud, which is why
the system scores the chain and the operator rather than the event.

---

### The decision graph

`classify → retrieve → read_transcript → recover_thresholds → decide →
verify_grounding → route`

What the agent is **not** given: the policy thresholds and the
social-engineering marker count. The thresholds come from the signed register;
the markers are read off the transcript. `clean_evidence()` strips both and a
test asserts it. In the online path the address and linkage features are not
taken from the caller either: the decision service drops them and serves them
from Redis.

### The signed policy register, and what it fixed

v1's agent parsed its thresholds out of whatever text retrieval returned, which
put the search index inside the trusted path. Anyone who could write a chunk
could hand the agent a different number, and a pattern filter did nothing about
it: a chunk that restates a real section with the figures altered contains no
imperative to match on.

v2 separates the two jobs that were wrongly fused.

| | job | trusted? |
|---|---|---|
| retrieval | find the section a human should read | no, and it is attacked in the test suite |
| register | supply the number the machine acts on | yes, HMAC-signed at build time |

Measured, on a poisoned corpus where planted chunks reach the top three on 52% of
cases: hold recall is 29.75% with no defence, 29.75% with the pattern filter,
29.75% with provenance checking, and **100% with the register**. Provenance stops
the agent believing a planted number but cannot supply the real one; the register
can, because the number never came from the index.

A second effect only showed up in v2. Parsing thresholds from text degrades as
the rulebook grows — retrieval has to find every applicable section on every
case or a rule becomes unevaluable — so on a *clean* corpus the parsed path now
reaches 68.88% hold recall against the register's 100%.

### The design that makes citations load-bearing

The corpus holds three generations of every policy family: a 2021 proposal that
was never in force, a 2023 revision now superseded, and the revision current
from 17 December 2026. **The thresholds differ between them.** A high-value
order is $800 under the current revision and $1,500 under the superseded one; the
new-destination window is 72 hours now and 24 hours before.

So an agent that cites a stale revision does not merely cite the wrong document,
it parses the wrong numbers and reaches a different decision. Stale citations
become measurable action errors rather than a cosmetic complaint. The ablation
below quantifies exactly that.

---

---

## What building the production path found

Three defects, each caught by a measurement added in v3, each fixed and re-measured.

1. **Training/serving skew in v2's own features.** Replaying every order through
   Redis and comparing with the warehouse showed 1,587 sessions disagreeing on the
   30-day address counts, 20 of them enough to flip a decision. The batch job
   ordered same-day orders by session id, not by time. The batch definition was
   moved to event time, the warehouse regenerated, and every v2 evaluation re-run.
   Parity is now 100% on 503,239 orders.
2. **Orders decided out of time order.** Kafka keyed by session spread one
   address's orders over partitions; 4 of 8,384 got a count computed before an
   earlier order to the same address was in. Orders are now keyed by destination
   address (in the gateway and the producer): 0 of 8,384.
3. **Half a second of waiting per request.** The first end-to-end run had a 653 ms
   median: the decider waited to fill a batch of 100 that never fills at 16
   requests in flight. It now decides what has arrived: 145 ms median at ~105
   requests/s, which is queueing on one decider (Little's law), not compute.

One more, about the method rather than the system: three end-to-end runs failed
~100 early requests closed and two plausible fixes did not help. The real cause
was that each run's fresh consumer group re-decided the previous runs' backlog
first. Topics are now recreated per run. The two readiness gates added along the
way (gateway health waits for its listener; the decider exports its assigned
partitions) are correct and kept, but they are not claimed as the fix.

---

## What is in the box

```
gateway/                 Spring Boot 3.5 / Java 21 enforcement point + JUnit
console/                 React 19 + TypeScript (Vite) console, built into static/
shipgate/
  agent.py               LangGraph decision graph
  investigator.py        tool-calling LangGraph investigator, interrupt before a hold
  ask.py                 ask-the-repository with file:line citations
  lc/                    LangChain: loaders, embeddings, FAISS, PGVector, retrievers
  online/                Kafka decision service, Redis feature store, Prometheus metrics
  register.py            HMAC-signed policy register
  policy.py              the decision function: pure f(evidence, thresholds)
  retrieval.py           BM25 + LSA index with version and injection filters
  corpus.py              versioned policy corpus (3 generations per family)
  generate.py            1.5M-session warehouse with planted fraud chains
  transcript.py, linkage.py, ranker.py, monitor.py, attest.py, features.py, api.py
deploy/prometheus/       scrape config, recording + alert rules, rule unit tests
deploy/terraform/        Render infrastructure
docker-compose.yml       the whole stack locally
experiments/             evals, attacks, ops, feature parity, stream, e2e, investigator
benchmarks/              policy and code retrieval, vector parity
tests/                   pytest (Python), gateway/src/test (JUnit), console/src/*.test.ts
mutate.py                planted-bug check
```

---

## Measured results

Full tables in [RESULTS.md](RESULTS.md), rendered from `results/*.json` by
`experiments/make_results_md.py` so the write-up cannot drift from the runs.

**The decision (49,928 cases, re-run on the corrected v3 data)**

- **99.972%** decision accuracy against what the current policy requires;
  **99.99%** grounded (5 cases where the governing section was crowded out are
  escalated, not released); **99.78%** citation precision over 2,259 holds;
  **0%** stale citations; 6.5 ms per case
- An independently written grader agrees on **500 of 500** gold cases
- Under threshold poisoning, hold recall is **29.75%** with no defence, with the
  injection filter, and with provenance checking; **100%** with the signed register
- Policy effectiveness: **93.26%** of planted fraud held, at a **4.59%** hold rate
  of which **12.18%** is fraud. Social-engineering chains after the planted tactic
  shift are the weak spot (**77.52%** recall overall); the CUSUM monitor on matured
  outcomes flags the shift 20 days after it starts, while the hold rate never
  leaves its band

**Checks:** 135 pytest tests, 5 JUnit integration tests against real Kafka and
Redis, 5 Vitest tests, `tsc --noEmit` strict, 4 promtool rule-test groups, and
**58 of 58** planted bugs caught (the full run caught 56; the two survivors were
real test gaps, now closed and re-checked).

**The production path (v3)**

- Redis online features vs the warehouse: **100%** match on 503,239 orders
  (99.68% before the event-time fix, with 20 decisions flipping)
- Kafka, 25,086 actions: **154/s** on one decider, **243/s** on two; 0 lost,
  0 duplicated, 0 orders with wrong online features; decisions match the policy
  label on **99.968%**
- SIGKILL after producing, before committing: 100 actions redelivered, **100**
  answered from the stored decision, **0** conflicting, **0** double-counted;
  next decision **~10 s** after the kill. With idempotency switched off the same
  crash leaves **33** orders counted twice in the address windows
- End to end through the gateway, 3,000 actions at concurrency 16: **105
  requests/s**, p50 **146 ms** / p99 **225 ms**, enforcement matches the policy
  label on **99.967%**; 300 retries with the same key all answered from store
  (p50 17 ms); with the decider stopped, **76 of 76** actions held and the
  fail-closed alert went pending at 34 s and firing 2 minutes later
- Retrieval, stated as it is: on policy questions BM25 reaches 50% hit@1 and the
  LSA hybrid only ties it; on code questions code-aware BM25 finds the right file
  first for **77%** of identifier questions but only **27%** of paraphrased ones.
  pgvector HNSW recall plateaus near **74%** on these vectors, and a selective
  filter on a global HNSW index returned **zero rows on every query**; a partial
  HNSW index fixes it (100% recall, 0.22 ms)

---

## How to run it

Everything at once (needs Docker):

```bash
docker compose up --build
# console http://localhost:8000   gateway http://localhost:8081   prometheus http://localhost:9090
```

Piece by piece, as the measurements were run:

```bash
pip install -r requirements-dev.txt
python -m shipgate.corpus && python -m shipgate.register
python -m shipgate.generate && python -m shipgate.features && python -m shipgate.demo_bundle

# batch evaluation (v2 suite, re-run on v3 data)
cd experiments && python run_eval.py --gold 500 && python run_ops.py && python run_attacks.py && cd ..

# online path (needs Kafka on :9092, Redis on SHIPGATE_REDIS_URL)
python experiments/run_feature_parity.py
python experiments/run_stream.py              # load, two consumers, crash (c), no-idempotency crash (d)
(cd gateway && mvn package) && python experiments/run_e2e.py

# retrieval and the investigator
python benchmarks/run_policy_retrieval.py && python benchmarks/run_code_retrieval.py
python benchmarks/run_vector_parity.py        # needs Postgres with pgvector
python experiments/run_investigator.py
python -m shipgate.ask "what happens if the decision service is down?"

# checks
python -m pytest tests -q && python mutate.py
(cd gateway && mvn test) && (cd console && npm ci && npm run build && npm test)
promtool test rules deploy/prometheus/shipgate.rules.test.yml
python experiments/make_results_md.py
```

`ANTHROPIC_API_KEY` in the environment switches the investigator and
`shipgate.ask` to Claude through `langchain-anthropic`. Set it as an environment
variable (Render dashboard, or your shell); never commit it or paste it into
code. Without it they run as described under limits.

---

## Deploying

**Render, quick:** `render.yaml` deploys the API and console (Python runtime) on
the committed demo slice: every governing policy document, 11,457 distractor
chunks, 2,500 sessions. Push to GitHub, then Render → New → Blueprint.

**Render, full:** `deploy/terraform/` describes the API, the decision worker, the
gateway (Docker), Redis (`noeviction`, because an evicted idempotency key would
let a redelivered action be decided twice) and Postgres. Render has no managed
Kafka; point `kafka_bootstrap` and the SASL variables at one. Pass secrets as
`TF_VAR_...` environment variables.

The free plan sleeps when idle and its filesystem is ephemeral: the attestation
log and paused investigations reset on redeploy.

### Endpoints

| Route | What it does |
|---|---|
| `GET /` | React console |
| `GET /api/health` | index size, signed thresholds, sessions, attestations |
| `GET /api/queue`, `GET /api/session/{id}` | review queue; run the agent on one action |
| `POST /api/review/{id}` | approve or release a hold (release must cite a section) |
| `GET /api/attestation` | hash-chain check and recent records |
| `POST /api/investigate/{account_id}` | run the investigator; pauses if it proposes a hold |
| `POST /api/investigate/resume/{thread_id}` | approve or decline the proposed hold |
| `GET /metrics` | Prometheus metrics |
| gateway `POST /v1/actions` | the enforcement call a channel makes |
| gateway `GET /actuator/prometheus` | gateway metrics |

---

## Limits, stated plainly

- **Carrier accounts are synthetic.** No real carrier customer, employee or
  transcript; the real data is regulations, complaints, retail orders and card
  transactions, each with its own gaps (REAL_DATA.md). Policy bodies are restatements written for this project; the
  citation identifiers are real so a reader can check them. Detection figures
  describe this generator, not the world.
- **No live LLM call has been measured.** No API key was available in the build
  environment. The decision agent never calls an LLM by design (the policy
  decides). The investigator and `shipgate.ask` call Claude through
  `langchain-anthropic` when `ANTHROPIC_API_KEY` is set; every figure for them
  here comes from the recorded planner, which drives the same tools in a fixed
  order. Its 100% scores test the tools, the approval interrupt, the label
  firewall and the grounding check, and are close to tautological (it evaluates
  exactly the actions the label is defined over). They are not evidence about
  LLM judgement.
- **The grounding check on summaries is a presence check.** It catches invented
  session ids, rules, documents and derived figures; a wrong small number passes
  if any tool printed that number.
- **No pretrained embedding model.** huggingface.co was not reachable, so the
  dense arm is LSA fitted on the corpus. That is why hybrid retrieval only ties
  BM25 and paraphrased questions are weak. `SHIPGATE_EMBEDDINGS=hf` switches to a
  sentence-transformer where one can be downloaded; that path is not measured.
- **The code-retrieval improvement is partly fitted.** The BM25 tokeniser was
  rebuilt after reading the first version's failures on the same 72 questions,
  which were written by the code's author.
- **Terraform is not validated.** `terraform fmt -check` passes, but
  `terraform validate` needs the Render provider from registry.terraform.io, which
  was blocked. Run `terraform init && terraform validate` before `plan`.
- **docker-compose was validated (`docker compose config`) but not run:** no
  Docker daemon in the build environment. Every service in it was run natively
  for the measurements (Kafka 4.3.2 KRaft, Redis 7.0, Postgres 16 + pgvector 1.0.0,
  Prometheus 3.5, the gateway jar).
- **Single-node everything.** One Kafka broker, replication factor 1, one Redis.
  Throughput is two CPU cores shared with the load generator.
- **The gateway reads every decision on every instance** (own consumer group per
  instance). Fine for a few instances; past that, a per-instance reply topic.
- **Render has no managed Kafka**; the full deploy needs one from elsewhere. The
  quick Render deploy runs the API and console only.
- The register's signing key is a build-time constant; the attestation log is a
  local file; paused investigations live in memory. All three reset on an
  ephemeral host and would be a managed key, a database and a checkpointer store
  in production.
- Queue-ranking precision is an upper bound (rule-generated data); the drift
  monitor's 20-day delay is the floor for an outcome-based monitor at a 14-day
  label delay; attackers do not adapt to being caught.
