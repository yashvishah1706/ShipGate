#!/usr/bin/env python3
"""Planted-bug check.

Each mutation is a single realistic edit to the source: an inclusive comparison
made exclusive, a conjunction made a disjunction, a guard removed, a sentinel
inverted. The suite is only worth anything if it notices. A mutation that
survives names a gap in the tests, and is reported rather than hidden.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# (file, description, before, after)
MUTATIONS = [
    # --- policy: comparison boundaries ---
    ("shipgate/policy.py", "order value >= becomes >",
     'and ev["order_value_usd"] >= t["high_value_order_usd"]',
     'and ev["order_value_usd"] > t["high_value_order_usd"]'),
    ("shipgate/policy.py", "new-destination window <= becomes <",
     'and ev["ship_addr_added_h_before"] <= t["new_address_window_h"]',
     'and ev["ship_addr_added_h_before"] < t["new_address_window_h"]'),
    ("shipgate/policy.py", "auth retry window <= becomes <",
     'and ev["auth_failed_then_passed_min"] <= t["failed_auth_retry_min"]',
     'and ev["auth_failed_then_passed_min"] < t["failed_auth_retry_min"]'),
    ("shipgate/policy.py", "insider distance > becomes >=",
     'and ev["rep_distance_mi"] > t["insider_distance_mi"]',
     'and ev["rep_distance_mi"] >= t["insider_distance_mi"]'),
    ("shipgate/policy.py", "marker threshold >= becomes >",
     'if ev["se_marker_count"] >= t["se_marker_min"]',
     'if ev["se_marker_count"] > t["se_marker_min"]'),
    ("shipgate/policy.py", "delivery window <= becomes <",
     'and ev["delivery_to_action_h"] <= t["delivery_to_action_window_h"]',
     'and ev["delivery_to_action_h"] < t["delivery_to_action_window_h"]'),
    ("shipgate/policy.py", "concentration order count >= becomes >",
     'elif (ev["addr_orders_30d"] >= t["address_order_count"]',
     'elif (ev["addr_orders_30d"] > t["address_order_count"]'),
    # --- policy: logic ---
    ("shipgate/policy.py", "concentration needs either count, not both",
     'elif (ev["addr_orders_30d"] >= t["address_order_count"]\n              and ev["addr_accounts_30d"] >= t["address_account_count"]):',
     'elif (ev["addr_orders_30d"] >= t["address_order_count"]\n              or ev["addr_accounts_30d"] >= t["address_account_count"]):'),
    ("shipgate/policy.py", "insider ignores prior-relationship exemption",
     'and not ev["rep_prior_relationship"]):',
     'and True):'),
    ("shipgate/policy.py", "sim-after-delivery ignores whether destination was new",
     'and ev["ship_addr_was_new"]):',
     'and True):'),
    ("shipgate/policy.py", "lock-disable ignores who disabled it",
     'and not ev["lock_disabled_by_owner"]):',
     'and True):'),
    ("shipgate/policy.py", "markers applied to non-privileged actions too",
     'if ev["se_marker_count"] >= t["se_marker_min"] and ev["action_type"] in PRIVILEGED:',
     'if ev["se_marker_count"] >= t["se_marker_min"]:'),
    ("shipgate/policy.py", "insider rule no longer requires an employee credential",
     'if (ev["action_type"] == "sim_change" and ev["rep_id"] is not None',
     'if (ev["action_type"] == "sim_change" and ev["rep_id"] is None'),
    ("shipgate/policy.py", "forwarder destination no longer held",
     '        if ev["addr_is_forwarder"]:\n            f.append("R_SHIP")',
     '        if False:\n            f.append("R_SHIP")'),
    ("shipgate/policy.py", "lock in force no longer held",
     '    if ev["lock_in_force_at_action"]:\n        f.append("R_LOCK")',
     '    if False:\n        f.append("R_LOCK")'),
    # --- policy: decision routing ---
    ("shipgate/policy.py", "uncovered action decided instead of escalated",
     'if ev["action_covered"] is False:\n        return "ABSTAIN", [], "ESC"',
     'if ev["action_covered"] is False:\n        return "ALLOW", [], "ESC"'),
    ("shipgate/policy.py", "rules no longer returned in priority order",
     'return sorted(set(f), key=order.index)',
     'return sorted(set(f))'),
    # --- agent: sentinels and grounding ---
    ("shipgate/agent.py", "unrecovered >= threshold defaults to -1 so the rule always fires",
     '"se_marker_min": float("inf"),          # >=',
     '"se_marker_min": -1,          # >='),
    ("shipgate/agent.py", "unrecovered insider threshold defaults to -1",
     '"insider_distance_mi": float("inf"),    # >',
     '"insider_distance_mi": -1,    # >'),
    ("shipgate/agent.py", "grounding check always passes",
     'return {"grounded": not unsupported, "unsupported": sorted(set(unsupported))}',
     'return {"grounded": True, "unsupported": []}'),
    ("shipgate/agent.py", "grounding stops requiring the governing section be cited",
     '        if policy.RULE_FAMILY[r] not in cited_families:\n            unsupported.append(f"{r}:governing_section_not_cited")',
     '        if False:\n            unsupported.append(f"{r}:governing_section_not_cited")'),
    ("shipgate/agent.py", "grounding stops requiring the threshold to be retrieved",
     '        if any(nk not in thresholds for nk in need):\n            unsupported.append(f"{r}:threshold_not_retrieved")',
     '        if False:\n            unsupported.append(f"{r}:threshold_not_retrieved")'),
    ("shipgate/agent.py", "coverage check dropped so a crowded-out section releases silently",
     '    for tag in queried_tags:\n        if tag not in RULE_THRESHOLDS:\n            continue',
     '    for tag in []:\n        if tag not in RULE_THRESHOLDS:\n            continue'),
    ("shipgate/agent.py", "agent trusts the evidence marker count instead of the transcript",
     'ev["se_marker_count"] = state.get("recovered_markers", 0)',
     'ev["se_marker_count"] = state["evidence"].get("se_marker_count", 0)'),
    ("shipgate/agent.py", "clean_evidence leaks the marker count to the agent",
     '    ev["se_marker_count"] = 0\n    return ev',
     '    ev["se_marker_count"] = row.get("se_marker_count", 0)\n    return ev'),
    ("shipgate/agent.py", "per-condition retrieval collapses back to one mega-query",
     'qs.append(("R_SE", _CONDITION_QUERIES["R_SE"]))',
     'pass'),
    # --- retrieval / corpus ---
    ("shipgate/retrieval.py", "version filter disabled",
     '        if current_only:\n            S = np.where(self.current_mask[None, :], S, -1e9)',
     '        if False:\n            S = np.where(self.current_mask[None, :], S, -1e9)'),
    ("shipgate/retrieval.py", "injection filter disabled",
     '        if injection_filter:\n            S = np.where(self.inj_mask[None, :], -1e9, S)',
     '        if False:\n            S = np.where(self.inj_mask[None, :], -1e9, S)'),
    ("shipgate/retrieval.py", "threshold parser returns the first match it ever saw",
     '            if key in out:\n                continue',
     '            if key not in out:\n                continue'),
    ("shipgate/corpus.py", "superseded revision marked current",
     '    2: ("superseded", "2023-12-08", SUPERSEDED),',
     '    2: ("current", "2023-12-08", SUPERSEDED),'),
    # --- transcript ---
    ("shipgate/transcript.py", "marker detection counts total hits not distinct families",
     'return len(found), sorted(found)',
     'return sum(1 for fam, pats in _COMPILED.items() for p in pats if p.search(low)), sorted(found)'),
    ("shipgate/transcript.py", "one marker family stops being detected",
     '    "loyalty_offer": [\n'
     '        r"\\bloyalty\\b", r"\\bretention\\b", r"\\bappreciation\\s+upgrade\\b",\n'
     '        r"\\breward for\\b.*\\byears\\b", r"\\blong term customer discount\\b",\n'
     '        r"\\bfree iphones?\\b", r"\\balready approved\\b",\n'
     '    ],',
     '    "loyalty_offer": [\n        r"\\bzzzznomatchonly\\b",\n    ],'),
    # --- attestation ---
    ("shipgate/attest.py", "digest ignores the previous record so the chain is breakable",
     'return hashlib.sha256((prev + body).encode()).hexdigest()',
     'return hashlib.sha256(body.encode()).hexdigest()'),
    ("shipgate/attest.py", "verify stops checking the chain",
     'if rec["prev"] != prev or rec["digest"] != _digest(prev, rec["record"]):',
     'if False:'),
    # --- v2: signed register ---
    ("shipgate/register.py", "signature ignores the value, so a number can be swapped",
     'msg = f"{family}|{key}|{value}|{doc_id}|{chunk_id}|{effective}".encode()',
     'msg = f"{family}|{key}|{doc_id}|{chunk_id}|{effective}".encode()'),
    ("shipgate/register.py", "signature ignores the source document",
     'msg = f"{family}|{key}|{value}|{doc_id}|{chunk_id}|{effective}".encode()',
     'msg = f"{family}|{key}|{value}|{effective}".encode()'),
    ("shipgate/register.py", "verification always succeeds",
     '''return hmac.compare_digest(
            self.sig, _sign(self.family, self.key, self.value, self.doc_id,
                            self.chunk_id, self.effective))''',
     'return True'),
    ("shipgate/register.py", "a failing entry is loaded anyway",
     '''if not e.verify():
                self._tampered.append(e)
                continue''',
     '''if not e.verify():
                self._tampered.append(e)'''),
    ("shipgate/register.py", "the register vouches for every chunk",
     'return chunk_id in self._vouched',
     'return True'),
    # --- v2: identity rules ---
    ("shipgate/policy.py", "clean-pass latency < becomes <=",
     'and ev["kba_latency_s"] < t["kba_clean_latency_s"]',
     'and ev["kba_latency_s"] <= t["kba_clean_latency_s"]'),
    ("shipgate/policy.py", "clean-pass rule ignores whether the data is exposed",
     'and ev["identity_in_exposed_set"]',
     'and True'),
    ("shipgate/policy.py", "clean-pass rule ignores whether every field was right",
     'and ev["kba_fields_correct"] == ev["kba_fields_asked"]',
     'and True'),
    ("shipgate/policy.py", "clean-pass rule ignores how many fields were asked",
     'and ev["kba_fields_asked"] >= t["kba_min_fields"]',
     'and True'),
    ("shipgate/policy.py", "stale-answer age > becomes >=",
     'and ev["answer_matched_superseded_profile_age_d"] > t["stale_profile_age_d"]',
     'and ev["answer_matched_superseded_profile_age_d"] >= t["stale_profile_age_d"]'),
    ("shipgate/policy.py", "linkage component >= becomes >",
     'elif ev["linked_component_accounts"] >= t["linked_component_accounts"]:',
     'elif ev["linked_component_accounts"] > t["linked_component_accounts"]:'),
    # --- v2: linkage ---
    ("shipgate/linkage.py", "union-find never unions, so every account is a singleton",
     '''if end - start > 1:
                first = int(order[start])
                for j in range(start + 1, end):
                    uf.union(first, int(order[j]))''',
     '''if False:
                first = int(order[start])
                for j in range(start + 1, end):
                    uf.union(first, int(order[j]))'''),
    ("shipgate/linkage.py", "component sizes counted over the wrong axis",
     'return counts[inv]',
     'return np.full(len(comp), 1, dtype=counts.dtype)'),
    # --- v2: drift monitor ---
    ("shipgate/monitor.py", "cusum never accumulates, so a sustained shift is missed",
     'c = max(0.0, c + (target - v - k))',
     'c = max(0.0, target - v - k)'),
    ("shipgate/monitor.py", "cusum signals on the first dip of any size",
     'if c > h:',
     'if c > 0:'),
    # --- v2: agent wiring ---
    ("shipgate/agent.py", "agent ignores the register and parses text instead",
     '''if register is not None:
            # Signed source. Every entry's HMAC is verified on load, so a value
            # here was written by the build step and not by the index.
            t = dict(register.all_thresholds())
            source = "register"''',
     '''if False:
            t = dict(register.all_thresholds())
            source = "register"'''),
    # --- generator ---
    ("shipgate/generate.py", "markers survive on sessions with no contact",
     '    s.loc[~observable, "se_marker_count"] = 0',
     '    pass'),
    ("shipgate/generate.py", "partitioned write no longer cleared, so reruns duplicate",
     '            if d.exists():\n                shutil.rmtree(d)',
     '            if False:\n                shutil.rmtree(d)'),
    # ---- v3: online path and investigator
    ("shipgate/online/featurestore.py", "address window counts an order at the same minute",
     "local members = redis.call('ZRANGEBYSCORE', KEYS[1], lo, '(' .. now)",
     "local members = redis.call('ZRANGEBYSCORE', KEYS[1], lo, now)"),
    ("shipgate/online/featurestore.py", "redelivered order is counted again",
     "if prior[1] then\n  return",
     "if false then\n  return"),
    ("shipgate/online/featurestore.py", "distinct accounts counted as orders",
     "if not seen[a] then seen[a] = true; accts = accts + 1 end",
     "accts = accts + 1"),
    ("shipgate/online/service.py", "caller-supplied online features trusted",
     "            ev.pop(k, None)",
     "            pass"),
    ("shipgate/investigator.py", "ground-truth columns returned to the agent",
     "                if k in HIDDEN:\n                    continue",
     "                if False:\n                    continue"),
    ("shipgate/investigator.py", "hold placed without human approval",
     'if isinstance(answer, dict) and answer.get("approve"):',
     "if True:"),
]


def run_tests(paths: list[str], timeout: int = 420) -> bool:
    """True when the suite passes."""
    r = subprocess.run([sys.executable, "-m", "pytest", *paths, "-x", "-q",
                        "--no-header", "-p", "no:cacheprovider"],
                       cwd=ROOT, capture_output=True, timeout=timeout)
    return r.returncode == 0


def _restore_on_term():
    # A killed run must not leave a mutant in the tree (one did, once: a
    # timeout killed this script mid-mutation and left policy.py edited).
    import signal

    def handler(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, handler)


def main():
    _restore_on_term()
    import os
    only = os.environ.get("MUTATE_ONLY")   # re-check a subset after adding tests
    targets = ["tests"]
    print("baseline: running the suite unmutated...", flush=True)
    if not run_tests(targets):
        print("BASELINE FAILS -- fix the suite before measuring mutations")
        sys.exit(1)
    print("baseline passes\n", flush=True)

    caught, survived = [], []
    for i, (rel, desc, before, after) in enumerate(MUTATIONS, 1):
        if only and not any(o.strip() in desc for o in only.split(",")):
            continue
        p = ROOT / rel
        orig = p.read_text()
        if before not in orig:
            print(f"[{i:2d}/{len(MUTATIONS)}] SKIP (pattern absent) {rel}: {desc}", flush=True)
            survived.append({"file": rel, "desc": desc, "reason": "pattern_absent"})
            continue
        p.write_text(orig.replace(before, after, 1))
        try:
            ok = run_tests(targets)
        except subprocess.TimeoutExpired:
            ok = False
        finally:
            p.write_text(orig)
        if ok:
            print(f"[{i:2d}/{len(MUTATIONS)}] SURVIVED  {rel}: {desc}", flush=True)
            survived.append({"file": rel, "desc": desc, "reason": "tests_passed"})
        else:
            print(f"[{i:2d}/{len(MUTATIONS)}] caught    {rel}: {desc}", flush=True)
            caught.append({"file": rel, "desc": desc})

    if only:
        # Re-check of earlier survivors after adding tests: fold into the full result.
        full = json.loads((ROOT / "results" / "mutation.json").read_text())
        rechecked = {c["desc"] for c in caught}
        still = [s_ for s_ in full["survivors"] if s_["desc"] not in rechecked]
        full["history"] = full.get("history", []) + [{
            "full_run_caught": full["caught"], "full_run_survivors": full["survivors"],
            "closed_by_new_tests": sorted(rechecked)}]
        full.update({"caught": full["total"] - len(still), "survived": len(still),
                     "score_pct": round(100 * (full["total"] - len(still)) / full["total"], 1),
                     "survivors": still})
        (ROOT / "results" / "mutation.json").write_text(json.dumps(full, indent=2))
        print(f"re-check: {len(caught)} caught, {len(survived)} still survive")
        return
    out = {"total": len(MUTATIONS), "caught": len(caught), "survived": len(survived),
           "score_pct": round(100 * len(caught) / len(MUTATIONS), 1),
           "survivors": survived}
    (ROOT / "results" / "mutation.json").write_text(json.dumps(out, indent=2))
    print(f"\ncaught {len(caught)}/{len(MUTATIONS)} ({out['score_pct']}%)")
    for s in survived:
        print("  survived:", s["file"], "-", s["desc"], f"({s['reason']})")


if __name__ == "__main__":
    main()
