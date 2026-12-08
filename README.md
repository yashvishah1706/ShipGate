# ShipGate

A hold-and-attest control for SIM change, port-out and device-order fraud.

Every privileged action is checked against the governing policy **text**, not
against hard-coded numbers. The agent retrieves the section, recovers the
thresholds from what it retrieved, reads the care transcript for
social-engineering indicators, decides, verifies that every claim it is about to
make is supported by a passage it actually cited, and routes the outcome. A hold
is a proposal; a human approves or rejects it and both outcomes are written to a
hash-chained attestation log.

**All data in this project is synthetic.** There are no real customers,
employees, orders, transcripts or carrier systems anywhere in it. The fraud
chains are planted by the generator and the mid-stream tactic shift is planted
too. Nothing is deployed against a real system.

---

## Why it is built this way

Three facts shaped the design.

1. **The attacker is often authorised.** In September 2026 a former AT&T retail
   employee in Portland was sentenced to 16 months for selling SIM swaps to a
   hacker who then drained customer bank accounts using intercepted reset codes.
   Because he had legitimate access, each individual action sat inside his normal
   permissions and account-level monitoring had nothing to flag.
2. **When it is not an insider, it is the customer being turned into one.** The
   current scam impersonates the carrier's loyalty department and has the victim
   read back the one-time code; in some cases the victim orders the handset
   themselves and forwards it on. That is the digital store, the warehouse, the
   delivery and the SIM swap in one chain.
3. **There is a compliance date.** The FCC's SIM swap and port-out rules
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

## What is in the box

```
shipgate/
  corpus.py       versioned policy knowledge base (3 generations per family)
  retrieval.py    hand-written BM25 + latent-semantic hybrid, version filter,
                  injection filter, threshold recovery from prose
  policy.py       the decision function: pure f(evidence, thresholds)
  generate.py     the synthetic warehouse and the planted fraud chains
  transcript.py   contact transcripts and social-engineering marker detection
  features.py     DuckDB views and the policy-effectiveness analysis
  agent.py        the LangGraph state graph
  attest.py       hash-chained append-only attestation log
  api.py          FastAPI service
  demo_bundle.py  builds the small deployable slice
static/           the review console
experiments/      run_eval.py, run_attacks.py, reference_grader.py
tests/            pytest suite
mutate.py         planted-bug check
```

### The agent graph

`classify → retrieve → read_transcript → recover_thresholds → decide →
verify_grounding → route`

Built on LangGraph 1.2.25 with langchain-core 1.9.2.

What the agent is **not** given: the policy thresholds, and the
social-engineering marker count. It has to retrieve the first and read the
second off the transcript. `clean_evidence()` strips both, and a test asserts it.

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

## How to run it

```bash
pip install -r requirements.txt

python -m shipgate.corpus        # build the policy index
python -m shipgate.generate      # build the warehouse (~3 min, ~175 MB)
python -m shipgate.features      # policy-effectiveness analysis
python -m shipgate.demo_bundle   # build the deployable slice

cd experiments
python run_eval.py --gold 500    # two-tier eval over ~50k cases (~9 min)
python run_attacks.py            # attacks and ablations (~15 min)

cd .. && python -m pytest tests -q
python mutate.py                 # planted-bug check
uvicorn shipgate.api:app --reload
```

---

## Deploying to Render

The repository commits `data/demo/` (about 8 MB: every governing policy document,
a slice of the distractor corpus, and 2,500 sessions) and ignores the full
warehouse and corpus. The service runs on that slice, so the whole code path is
live — real retrieval over a real index, real policy versions, the real agent —
at a size that deploys.

**From the Render dashboard**

1. Push this repository to GitHub.
2. Render → **New** → **Blueprint**, point it at the repository. `render.yaml`
   is picked up and creates the web service.
3. Or **New** → **Web Service** → Python, with
   build `pip install -r requirements.txt`
   and start `uvicorn shipgate.api:app --host 0.0.0.0 --port $PORT`.
4. Health check path: `/api/health`.

The Dockerfile is there if you would rather deploy a container; `render.yaml`
uses the Python runtime because it is faster to build.

Two things to know about the free plan: the service sleeps when idle, and the
first request after a sleep pays for building the retrieval index, which takes a
few seconds on the demo slice. The filesystem is ephemeral, so the attestation
log resets on redeploy — fine for a demo, and not to be described as durable.

### Endpoints

| Route | What it does |
|---|---|
| `GET /` | review console |
| `GET /api/health` | index size, session count, attestation count |
| `GET /api/queue` | the review queue, holds first |
| `GET /api/session/{id}` | runs the agent and returns decision, evidence, recovered thresholds, cited passages, transcript |
| `POST /api/review/{id}` | approve or release; a release must cite a section |
| `GET /api/attestation` | chain verification and recent records |
| `GET /api/metrics` | the measured results in this README |

---

## Scale

| Layer | Size |
|---|---|
| Sessions | 1,500,000 over 120 days |
| Events | 4,549,189 (login, action, fulfilment, delivery, notification, lock change) |
| Care transcripts | 202,257 |
| Accounts / reps / stores / addresses | 500,000 / 2,500 / 400 / 700,000 |
| Policy corpus | 9,025 documents, 89,768 chunks |
| Eval cases | 49,928 tier 1, 500 gold tier 2, 10,000 for attacks and ablations |

Stored as Parquet partitioned by day, queried with DuckDB.

---

## Measured results

Full tables in [RESULTS.md](RESULTS.md), rendered from `results/*.json` by
`experiments/make_results_md.py` so the write-up cannot drift from the runs.

Headlines, on 49,928 cases:

- **99.98%** decision accuracy against what the current policy requires, with the
  agent having had to retrieve the section and recover the thresholds itself
- **100%** of findings fully grounded; **100%** citation precision across 1,561
  required holds; zero stale citations
- **100%** hold recall, **99.36%** hold precision. The ten false holds all trace
  to the transcript detector over-counting an indicator (0.35% of contacts), which
  errs toward holding rather than releasing
- **99.65%** of indicator counts recovered exactly from transcript text, with
  **0%** under-counting
- Tier 2, an independently written grader on 500 gold cases: **100%** pass and
  **100%** raw agreement with tier 1, which is what licenses the cheap grader
  across the whole set
- **36 of 36** planted bugs caught
- 8.58 ms per case, 2.15 retrieval queries per case

And the findings that are not flattering, which are the useful ones:

- A correctly applied policy holds **3.12%** of privileged actions and only
  **13.95%** of that queue is actually fraud. The review load is the real cost of
  the control.
- After the planted tactic shift at day 70, recall on social-engineering chains
  falls from **100% to 42.24%** while the hold rate moves from 3.161% to 3.055%.
  The surface metric stays quiet through a halving of detection.
- The regex injection filter does **nothing** against threshold poisoning: hold
  recall 48.53% with and without it. Provenance checking does not restore
  detection either; it converts 1,827 silent releases into explicit escalations.
  That is a better failure, not a fix.

## Limits, stated plainly

- Everything is synthetic. No real customer, employee, order, transcript or
  carrier system. Not deployed against anything real.
- **Policy document bodies are synthetic restatements written for this project.**
  No regulatory text is reproduced. The citation identifiers are real and point
  at the obligations the restatements paraphrase, so a reader can check them.
- The fraud chains and the drift are planted by `generate.py`, so detection
  figures describe this generator, not the world.
- Decision accuracy measures whether the agent **retrieves the right section,
  recovers the right thresholds and reads the markers correctly**. Once the
  thresholds are recovered, the comparison is deterministic arithmetic. It is not
  a measure of independent legal reasoning.
- No LLM is called at inference time. The reasoning path is deterministic. That
  keeps a 50,000-case eval affordable and reproducible; it also means nothing
  here demonstrates LLM answer quality.
- The distractor corpus is programmatically generated filler. It makes retrieval
  discriminate, but its vocabulary is narrow compared with a real knowledge base
  (511 index terms), so retrieval is easier here than it would be in production.
- Cohen's kappa is degenerate when both graders pass everything; read the raw
  agreement and the disagreement list instead.
- Address concentration is computed over the generated order history, so it is
  internally consistent but not calibrated against real reshipping behaviour.
- The console is vanilla JavaScript, not React.
- The attestation log is a local append-only file. On an ephemeral host it resets
  on redeploy.
