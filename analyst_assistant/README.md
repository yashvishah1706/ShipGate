# Analyst policy assistant (part of ShipGate)

The question-answering side of ShipGate. ShipGate decides whether to hold a SIM change, port-out or device order; this LangGraph agent is the helper an analyst talks to while working those holds. It answers policy questions from a knowledge base with citations, checks phone numbers against a fraud watchlist, and asks a human to approve risky actions like placing an account hold.

NovaTel is a fictional carrier. All policies and phone numbers are made up for this project.

## What it does

An analyst asks a question, and the graph picks a path:

| Question | Path |
|---|---|
| Prompt injection ("ignore your instructions...") | Blocked before any model call |
| Off-topic ("who won the cricket match?") | Polite refusal |
| Contains a phone number | Watchlist tool lookup (no model call) |
| Phone number + "hold / freeze / block" | Pauses with `interrupt()` until a human approves |
| Policy question | Retrieve → grade → generate with citations → check |

The policy path is corrective RAG:

```
retrieve → grade (all chunks in one call)
   ├─ some chunks kept → generate (answer with [1] citations) → check
   │                                         ├─ passes → answer + sources
   │                                         └─ fails  → "I don't know"
   └─ none kept → rewrite the search query → retrieve again (max 2 tries) → "I don't know"
```

`check` runs a PIN/password guard (a regex that blocks answers asking for a PIN but allows "never share your PIN") and an LLM groundedness check.

## Design choices

- **Code decides when it can.** Phone numbers and action words are routed by rules, so those paths are fast, free and predictable. The model only decides "policy or off-topic".
- **One grading call.** All retrieved chunks are graded in a single structured-output call instead of one call per chunk.
- **Separate judge model.** Grading and groundedness use a `judge` model that can be smaller and cheaper than the answer model.
- **Fail closed on answers.** Any failed check returns "I don't know, please escalate", never a guess. Grading fails open, because the check step still guards the answer.
- **Human in the loop for actions.** Placing a hold needs explicit approval.
- **Audit log.** Every run records each step it took.

## Run it

Needs [Ollama](https://ollama.com) with two local models (free, no API key):

```bash
ollama pull llama3.2
ollama pull nomic-embed-text
cd analyst_assistant
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python assistant.py
```

On the hold request it stops and asks `APPROVAL NEEDED: hold on +15550199? (yes/no)`.

To test the graph wiring without Ollama:

```bash
python tests_wiring.py
```

## Built with

LangGraph (StateGraph, conditional edges, `interrupt`, checkpointer), LangChain (structured output, vector store retriever, text splitter), Ollama (llama3.2, nomic-embed-text).

## Tests

- `python tests_wiring.py` checks every path with stand-in models (about 2 seconds).
- `python test_regressions.py` locks in the three bugs found on a real llama run: a PIN guard that blocked a correct answer, an off-topic question that reached the model, and a junk rewrite that was searched.
- `python eval_real.py` runs the question set on your real llama (needs Ollama). Run it after every change.
