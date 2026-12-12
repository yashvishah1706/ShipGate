"""Account investigator: a tool-calling LangGraph agent.

Where the hold-and-attest agent decides one action, the investigator answers
"what is going on with this account?" by calling tools over the account's
records, the same way an analyst would:

    get_account            tenure, lock setting, exposure, linkage component
    get_recent_actions     the account's privileged actions, evidence only
    get_account_events     SIM changes, port-outs, lock and address changes
    get_address_activity   orders and distinct accounts shipping to an address
    get_linked_accounts    accounts sharing a payment instrument or device
    evaluate_action        run the ShipGate decision on one action
    search_policy          the governing section for a rule family
    place_hold             the only tool that changes anything -- it pauses the
                           graph (LangGraph interrupt) until a human approves

Two guarantees, both tested:
  - no tool returns ground truth (fraud labels, policy labels, which employees
    are compromised): the agent sees what an analyst would see;
  - a hold is never recorded without a human approving it.

The model is Claude through LangChain (ChatAnthropic) when ANTHROPIC_API_KEY is
set. Without a key a recorded planner drives the same tools in a fixed order so
the graph, tools, interrupt and grounding check run end to end. Results from
the planner are labelled as such and say nothing about LLM reasoning quality.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from functools import lru_cache
from typing import Any

import duckdb
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import interrupt

from .config import DATA, WAREHOUSE

PRIVILEGED = ("sim_change", "port_out", "device_order", "esim_partner_transfer", "line_add",
              "address_change")
# Columns an analyst may see. Ground truth never leaves the data layer.
HIDDEN = {"is_fraud", "fraud_type", "chain_id", "label_decision", "label_rules",
          "se_marker_count", "compromised"}
SYSTEM = (
    "You are a fraud analyst's assistant at a wireless carrier. Investigate the account "
    "with the tools. Evaluate each recent privileged action with evaluate_action; look at "
    "address activity for device orders and at linked accounts. If an action is decided "
    "HOLD, find the governing section with search_policy and propose a hold with "
    "place_hold (a human approves it). Finish with a short summary. Every number, session "
    "id, rule and document id in the summary must come from a tool result.")


# ------------------------------------------------------------------ data layer
class AccountData:
    def __init__(self):
        self.con = duckdb.connect()
        self.con.execute("PRAGMA threads=2")
        sess = WAREHOUSE / "sessions"
        if sess.exists():
            from .features import connect
            self.con = connect()
            self.full = True
            self.profile = True
        else:
            self.con.execute(f"CREATE VIEW sessions AS SELECT * FROM read_parquet('{DATA / 'demo' / 'sessions.parquet'}')")
            self.full = False
            # The deployed demo carries the profiles, linkage groups and event history
            # of its own accounts (data/demo/mini), so every tool still has data.
            mini = DATA / "demo" / "mini"
            self.profile = (mini / "accounts.parquet").exists() and (mini / "events.parquet").exists()
            if self.profile:
                for t in ("accounts", "events"):
                    self.con.execute(f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{mini / (t + '.parquet')}')")

    def rows(self, sql: str, params) -> list[dict]:
        # fetchall, not fetchdf: keeps pandas out of the web server's memory.
        # Claude often asks for several lookups at once and LangGraph runs them in
        # parallel threads. One DuckDB connection refuses a second query while
        # busy, so each query gets its own cursor (a separate connection to the
        # same database, which also sees the views).
        cur = self.con.cursor().execute(sql, list(params))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, t)) for t in cur.fetchall()]

    def q(self, sql: str, *params) -> list[dict]:
        rows = self.rows(sql, params)
        out = []
        for r in rows:
            clean = {}
            for k, v in r.items():
                if k in HIDDEN:
                    continue
                if hasattr(v, "item"):
                    v = v.item()
                if isinstance(v, float) and v != v:
                    v = None
                clean[k] = v
            out.append(clean)
        return out


@lru_cache(maxsize=1)
def data() -> AccountData:
    return AccountData()


@lru_cache(maxsize=1)
def _decider():
    # Reuse the web server's decision graph when it is running, so a second
    # copy of the index is never built (and Kafka's client is never imported).
    try:
        from . import api
        return api._load()["app"]
    except Exception:
        from .online.service import build_agent
        return build_agent()


@lru_cache(maxsize=1)
def _policy_index():
    from .frozen_index import load_policy_index
    return load_policy_index([json.loads(l) for l in open(DATA / "demo" / "chunks.jsonl")])


# ------------------------------------------------------------------ tools
@tool
def get_account(account_id: int) -> str:
    """Account profile: tenure, whether Wireless Account Lock is enabled, whether the
    identity appears in a known breach set, and the size of its linkage component."""
    d = data()
    if not d.profile:
        return json.dumps({"account_id": account_id, "note": "profile table not in demo bundle"})
    r = d.q("SELECT account_id, tenure_days, lock_enabled, identity_in_exposed_set, "
            "component_accounts FROM accounts WHERE account_id = ?", account_id)
    return json.dumps(r[0] if r else {"error": f"no account {account_id}"})


@tool
def get_recent_actions(account_id: int, limit: int = 8) -> str:
    """The account's most recent privileged actions (SIM change, port-out, device order,
    eSIM transfer, line add, address change) with the evidence recorded for each."""
    rows = data().q(
        "SELECT session_id, day, minute_of_day, channel, action_type, order_value_usd, "
        "ship_addr_id, ship_addr_was_new, lock_in_force_at_action, kba_performed, "
        "rep_id FROM sessions WHERE account_id = ? AND action_type IN "
        f"{PRIVILEGED} ORDER BY day DESC, minute_of_day DESC LIMIT ?", account_id, limit)
    return json.dumps(rows)


@tool
def get_account_events(account_id: int, days_back: int = 30) -> str:
    """Account events in the last days_back days before its latest activity: SIM
    changes, port-outs, lock changes, address changes, logins."""
    d = data()
    if not d.profile:
        return json.dumps({"note": "event log not in demo bundle"})
    rows = d.q("""SELECT day, minute_of_day, event_type, session_id FROM events
                  WHERE account_id = ? AND day >= (SELECT max(day) FROM events WHERE account_id = ?) - ?
                  AND event_type IN ('sim_change','port_out','lock_change','address_change','esim_partner_transfer')
                  ORDER BY day DESC, minute_of_day DESC LIMIT 40""", account_id, account_id, days_back)
    return json.dumps(rows)


@tool
def get_address_activity(ship_addr_id: int) -> str:
    """Device orders shipped to this address: total, distinct accounts, and whether it
    is a known parcel forwarder."""
    d = data()
    rows = d.q("""SELECT count(*) AS orders, count(DISTINCT account_id) AS accounts,
                         min(day) AS first_day, max(day) AS last_day,
                         bool_or(addr_is_forwarder) AS known_forwarder
                  FROM sessions WHERE ship_addr_id = ? AND action_type = 'device_order'""", ship_addr_id)
    return json.dumps({"ship_addr_id": ship_addr_id, **(rows[0] if rows else {})})


@tool
def get_linked_accounts(account_id: int, limit: int = 15) -> str:
    """Accounts that share a payment instrument or device fingerprint with this one."""
    d = data()
    if not d.profile:
        return json.dumps({"note": "linkage table not in demo bundle"})
    rows = d.q("""SELECT b.account_id, b.tenure_days,
                         (b.payment_instrument_id = a.payment_instrument_id) AS shares_payment,
                         (b.device_fp_id = a.device_fp_id) AS shares_device
                  FROM accounts a JOIN accounts b ON b.component_id = a.component_id
                  WHERE a.account_id = ? AND b.account_id <> a.account_id LIMIT ?""", account_id, limit)
    size = d.q("SELECT component_accounts FROM accounts WHERE account_id = ?", account_id)
    return json.dumps({"component_accounts": size[0]["component_accounts"] if size else None,
                       "linked": rows})


@tool
def evaluate_action(session_id: int) -> str:
    """Run the ShipGate hold-and-attest decision on one action: decision, rules fired,
    and the policy sections cited."""
    from .agent import clean_evidence
    d = data()
    rows = d.rows("SELECT * FROM sessions WHERE session_id = ?", [session_id])
    if not rows:
        return json.dumps({"error": f"no session {session_id}"})
    r = rows[0]
    tr = None
    if d.full:
        t = d.con.cursor().execute("SELECT text FROM transcripts WHERE session_id = ?", [session_id]).fetchall()
        tr = t[0][0] if t else None
    else:
        tr = r.get("transcript")
    out = _decider().invoke({"evidence": clean_evidence(r), "transcript": tr})
    return json.dumps({"session_id": session_id, "decision": out["decision"], "fired": out["fired"],
                       "citations": [c["doc_id"] for c in out["citations"]],
                       "grounded": bool(out["grounded"]), "finding": out["finding"]})


@tool
def search_policy(query: str) -> str:
    """Search the current policy corpus; returns the top sections with doc ids."""
    hits = _policy_index().search([query], k=3, mode="bm25")[0]
    return json.dumps([{"doc_id": h["doc_id"], "citation": h.get("citation"),
                        "text": h["text"][:300]} for h in hits])


_HOLDS: list[dict] = []          # what was actually placed, for tests and the API


@tool
def place_hold(session_id: int, rule: str, reason: str) -> str:
    """Propose holding one action. Pauses for a human to approve or decline; nothing is
    held unless they approve."""
    answer = interrupt({"proposed_hold": {"session_id": session_id, "rule": rule, "reason": reason}})
    if isinstance(answer, dict) and answer.get("approve"):
        rec = {"session_id": session_id, "rule": rule, "reason": reason,
               "approved_by": answer.get("reviewer", "unnamed")}
        _HOLDS.append(rec)
        _log_decision({"session_id": session_id, "reviewer": rec["approved_by"], "action": "approve_hold",
                       "reason": reason, "cited_rule": rule, "source": "investigator"})
        return json.dumps({"held": True, **rec})
    who = (answer or {}).get("reviewer", "unnamed")
    _log_decision({"session_id": session_id, "reviewer": who, "action": "decline_hold",
                   "reason": reason, "cited_rule": rule, "source": "investigator"})
    return json.dumps({"held": False, "session_id": session_id, "declined_by": who})


def _log_decision(payload: dict) -> None:
    from datetime import datetime, timezone
    from .attest import shared_log
    payload["at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    shared_log(os.environ.get("SHIPGATE_LOG", DATA / "attestation.jsonl")).append(payload)


TOOLS = [get_account, get_recent_actions, get_account_events, get_address_activity,
         get_linked_accounts, evaluate_action, search_policy, place_hold]
READ_ONLY = [t for t in TOOLS if t.name != "place_hold"]

RULE_QUERY = {"R_LOCK": "wireless account lock in force", "R_SHIP": "device order destination concentration forwarder",
              "R_SIM": "SIM change after device delivery", "R_SE": "social engineering indicators contact",
              "R_INS": "employee distance prior relationship insider", "R_AUTH": "failed authentication retry",
              "R_KBA_STALE": "knowledge based answers superseded profile", "R_KBA_CLEAN": "knowledge check exposed identity",
              "R_ORD": "order value new address"}


# ------------------------------------------------------------------ recorded planner
class RecordedPlanner(BaseChatModel):
    """Deterministic stand-in for the LLM: same tool interface, fixed plan.

    It reads tool results from the message history and decides the next call by
    rule. It is here so the graph runs without an API key; it is not evidence
    that an LLM would investigate well.
    """

    max_actions: int = 5

    @property
    def _llm_type(self) -> str:
        return "recorded-planner"

    def bind_tools(self, tools, **kw):
        return self

    def _call(self, name, **args) -> AIMessage:
        return AIMessage(content="", tool_calls=[{"name": name, "args": args,
                                                  "id": f"call_{uuid.uuid4().hex[:10]}"}])

    def _generate(self, messages, stop=None, run_manager=None, **kw) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next(messages))])

    def _next(self, messages) -> AIMessage:
        acct = int(re.search(r"account (\d+)", next(m.content for m in messages
                                                   if isinstance(m, HumanMessage))).group(1))
        done: dict[str, list] = {}
        for m in messages:
            if isinstance(m, ToolMessage):
                done.setdefault(m.name, []).append(json.loads(m.content))
        if "get_account" not in done:
            return self._call("get_account", account_id=acct)
        if "get_recent_actions" not in done:
            return self._call("get_recent_actions", account_id=acct, limit=8)
        actions = done["get_recent_actions"][0][: self.max_actions]
        evaluated = {e["session_id"] for e in done.get("evaluate_action", [])}
        for a in actions:
            if a["session_id"] not in evaluated:
                return self._call("evaluate_action", session_id=a["session_id"])
        looked = {x["ship_addr_id"] for x in done.get("get_address_activity", [])}
        for a in actions:
            if a["action_type"] == "device_order" and a.get("ship_addr_id") is not None \
                    and a["ship_addr_id"] not in looked:
                return self._call("get_address_activity", ship_addr_id=a["ship_addr_id"])
        if "get_linked_accounts" not in done:
            return self._call("get_linked_accounts", account_id=acct)
        holds = [e for e in done.get("evaluate_action", []) if e.get("decision") == "HOLD"]
        if holds and "search_policy" not in done:
            return self._call("search_policy", query=RULE_QUERY.get(holds[0]["fired"][0], holds[0]["fired"][0]))
        if holds and "place_hold" not in done:
            h = holds[0]
            return self._call("place_hold", session_id=h["session_id"], rule=h["fired"][0],
                              reason=h["finding"][:200])
        return AIMessage(content=self._summary(acct, done))

    @staticmethod
    def _summary(acct, done) -> str:
        ev = done.get("evaluate_action", [])
        # Only facts a tool returned: no derived counts, which the grounding
        # check would rightly flag as unsupported.
        parts = [f"Account {acct}. Recent privileged actions: " + ", ".join(
            f"#{e['session_id']} {e['decision']}" for e in ev) + "."]
        for e in ev:
            if e["decision"] != "ALLOW":
                parts.append(f"Session #{e['session_id']} {e['decision']} under "
                             f"{', '.join(e['fired']) or 'escalation'} citing {', '.join(e['citations'])}.")
        la = done.get("get_linked_accounts", [{}])[0]
        if la.get("component_accounts"):
            parts.append(f"Linkage component holds {la['component_accounts']} accounts.")
        for a in done.get("get_address_activity", []):
            parts.append(f"Address {a['ship_addr_id']} received {a['orders']} device orders "
                         f"from {a['accounts']} accounts.")
        for p in done.get("place_hold", []):
            parts.append(f"Hold on #{p['session_id']} " + ("approved." if p.get("held") else "declined."))
        return " ".join(parts)


def make_model():
    if os.environ.get("ANTHROPIC_API_KEY"):
        from langchain_anthropic import ChatAnthropic
        name = os.environ.get("SHIPGATE_LLM_MODEL", "claude-sonnet-5-5")
        # No temperature: newer Claude models refuse a non-default value.
        return ChatAnthropic(model=name, max_tokens=1500), name, True
    return RecordedPlanner(), "recorded-planner", False


# ------------------------------------------------------------------ graph
def build_investigator(model=None, checkpointer=None):
    model = model or make_model()[0]
    bound = model.bind_tools(TOOLS)

    def agent(state: MessagesState):
        msgs = state["messages"]
        if not any(isinstance(m, SystemMessage) for m in msgs):
            msgs = [SystemMessage(SYSTEM)] + msgs
        return {"messages": [bound.invoke(msgs)]}

    def route(state: MessagesState):
        last = state["messages"][-1]
        return "tools" if getattr(last, "tool_calls", None) else END

    g = StateGraph(MessagesState)
    g.add_node("agent", agent)
    g.add_node("tools", ToolNode(TOOLS))
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", route, {"tools": "tools", END: END})
    g.add_edge("tools", "agent")
    return g.compile(checkpointer=checkpointer or MemorySaver())


# ------------------------------------------------------------------ grounding
_CLAIM = re.compile(r"#?\b(\d+(?:\.\d+)?)\b|\b(R_[A-Z_]+)\b|\b([A-Z]{2,5}-[A-Z0-9]+(?:-v\d+)?(?:-\d+)?)\b")


def check_claims(summary: str, tool_texts: list[str]) -> tuple[int, list[str]]:
    """Every number, rule id and doc id in the summary must appear in a tool result.

    A presence check, so it is strong on ids and weak on small numbers: a wrong
    "3" passes if any tool printed a 3. It catches invented ids, rules and
    documents, and derived figures the tools never returned.
    """
    corpus = "\n".join(tool_texts)
    nums = set(re.findall(r"-?\d+(?:\.\d+)?", corpus))
    claims, bad = 0, []
    for m in _CLAIM.finditer(summary):
        tok = next(g for g in m.groups() if g)
        claims += 1
        ok = (tok in nums) if tok[0].isdigit() else (tok in corpus)
        if not ok:
            bad.append(tok)
    return claims, bad


def _report(app, cfg, account_id, model_name, live) -> dict:
    st = app.get_state(cfg)
    msgs = st.values["messages"]
    calls, texts = [], []
    results = {m.tool_call_id: m for m in msgs if isinstance(m, ToolMessage)}
    for m in msgs:
        for tc in getattr(m, "tool_calls", None) or []:
            res = results.get(tc["id"])
            texts.append(res.content if res else "")
            calls.append({"tool": tc["name"], "args": tc["args"],
                          "result_summary": (res.content[:160] + ("…" if len(res.content) > 160 else ""))
                          if res else "(waiting)"})
    pending = None
    for task in st.tasks:
        for it in task.interrupts:
            pending = it.value.get("proposed_hold")
    final = msgs[-1].content if isinstance(msgs[-1], AIMessage) and not msgs[-1].tool_calls else ""
    if isinstance(final, list):
        final = " ".join(p.get("text", "") for p in final if isinstance(p, dict))
    n, bad = check_claims(final, texts) if final else (0, [])
    return {"account_id": account_id, "model": model_name, "live_llm": live,
            "tool_calls": calls, "summary": final or "Paused: the agent wants to place a hold and is waiting for your decision.",
            "claims_checked": n, "claims_unsupported": bad,
            "proposed_hold": pending, "awaiting_approval": pending is not None,
            "thread_id": cfg["configurable"]["thread_id"]}


def llm_error_text(e: Exception) -> str:
    """A short, plain reason the live model failed. Never includes the key."""
    name = type(e).__name__
    raw = str(e)
    low = (name + " " + raw).lower()
    if "authentication" in low or "invalid x-api-key" in low or "401" in raw:
        why = "the API key was rejected. Check that ANTHROPIC_API_KEY in Render is the full key, with no spaces."
    elif "credit" in low or "billing" in low:
        why = "the Anthropic account has no credit left. Add credit under Settings → Billing in the Anthropic console."
    elif "not_found" in low or "model" in low and "404" in raw:
        why = "the model name was not found. Set SHIPGATE_LLM_MODEL in Render to a model your key can use."
    elif "rate" in low and "limit" in low or "429" in raw or "overloaded" in low:
        why = "Claude is busy or rate-limited right now. Try again in a minute."
    else:
        why = f"{name}: {raw[:180]}"
    return "Claude could not run, so this used the recorded plan: " + why


class Investigator:
    """Holds one compiled graph and its checkpointer so a paused thread can resume."""

    def __init__(self, model=None):
        if model is None:
            model, self.model_name, self.live = make_model()
        else:
            self.model_name, self.live = getattr(model, "_llm_type", "custom"), False
        self.app = build_investigator(model)
        self._fallback = None
        self.threads: dict[str, str] = {}   # thread id -> "live" | "fallback"

    def _recorded(self):
        if self._fallback is None:
            self._fallback = build_investigator(RecordedPlanner())
        return self._fallback

    def start(self, account_id: int) -> dict:
        cfg = {"configurable": {"thread_id": uuid.uuid4().hex}, "recursion_limit": 60}
        msg = {"messages": [HumanMessage(f"Investigate account {account_id}.")]}
        try:
            self.app.invoke(msg, cfg)
        except Exception as e:  # noqa: BLE001
            if not self.live:
                raise
            # The live model failed (bad key, no credit, rate limit, model error).
            # Run the recorded plan instead so the page still works, and say why.
            cfg = {"configurable": {"thread_id": uuid.uuid4().hex}, "recursion_limit": 60}
            self._recorded().invoke(msg, cfg)
            self.threads[cfg["configurable"]["thread_id"]] = "fallback"
            out = _report(self._recorded(), cfg, account_id, "recorded-planner", False)
            out["llm_error"] = llm_error_text(e)
            return out
        self.threads[cfg["configurable"]["thread_id"]] = "live"
        return _report(self.app, cfg, account_id, self.model_name, self.live)

    def resume(self, thread_id: str, approve: bool, reviewer: str) -> dict:
        from langgraph.types import Command
        cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}
        fallback = self.threads.get(thread_id) == "fallback"
        app = self._recorded() if fallback else self.app
        first = app.get_state(cfg).values["messages"][0].content
        acct = int(re.search(r"account (\d+)", first).group(1))
        app.invoke(Command(resume={"approve": approve, "reviewer": reviewer}), cfg)
        if fallback:
            return _report(app, cfg, acct, "recorded-planner", False)
        return _report(app, cfg, acct, self.model_name, self.live)
