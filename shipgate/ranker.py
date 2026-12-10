"""Ranking the hold queue.

The policy, correctly applied, produces a queue that is mostly false alarms.
That is not a bug in the policy: a rule like the failed-authentication one is a
regulatory obligation, and a carrier has to act on it. But holding every such
session and handing an analyst an unordered list wastes nearly all of the work.

So the policy decides WHETHER to hold, and this decides WHAT TO LOOK AT FIRST.
The two are kept apart on purpose: the hold is defensible by citation, and the
ordering is a convenience that never suppresses a hold.

Trained on matured outcomes only. Confirmed fraud arrives after a delay, so a
production version retrains on a lag; that lag is modelled here, not wished away.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, roc_auc_score

from . import policy

NUMERIC = [
    "order_value_usd", "ship_addr_added_h_before", "auth_failed_then_passed_min",
    "lock_disabled_min_before", "delivery_to_action_h", "rep_distance_mi",
    "addr_orders_30d", "addr_accounts_30d", "se_marker_count",
    "kba_fields_asked", "kba_fields_correct", "kba_latency_s",
    "answer_matched_superseded_profile_age_d", "linked_component_accounts",
]
BOOLEAN = [
    "ship_addr_was_new", "lock_in_force_at_action", "lock_disabled_by_owner",
    "addr_is_forwarder", "rep_prior_relationship", "identity_in_exposed_set",
    "kba_performed", "kba_first_try_pass",
]
CATEGORICAL = ["channel", "action_type"]
RULES = [r for r, _, _ in policy.RULES]


def featurise(df: pd.DataFrame) -> pd.DataFrame:
    X = pd.DataFrame(index=df.index)
    for c in NUMERIC:
        X[c] = pd.to_numeric(df[c], errors="coerce").astype("float32")
    for c in BOOLEAN:
        X[c] = df[c].fillna(False).astype("int8")
    for c in CATEGORICAL:
        for v in sorted(df[c].dropna().unique()):
            X[f"{c}={v}"] = (df[c] == v).astype("int8")
    fired = df["label_rules"].fillna("")
    for r in RULES:
        X[f"fired_{r}"] = fired.str.contains(r, regex=False).astype("int8")
    X["n_rules_fired"] = fired.apply(lambda s_: 0 if not s_ else len(s_.split("|"))).astype("int8")
    X["rep_attributed"] = (pd.to_numeric(df["rep_id"], errors="coerce") >= 0).astype("int8")
    return X


def precision_at_k(y: np.ndarray, score: np.ndarray, k: int) -> float | None:
    if len(y) < k:
        return None
    idx = np.argsort(-score)[:k]
    return round(100 * float(y[idx].mean()), 2)


def evaluate(df_holds: pd.DataFrame, train_before_day: int = 70,
             seed: int = 7) -> dict:
    """Train on held sessions before the cut, score the ones after it."""
    tr = df_holds[df_holds["day"] < train_before_day]
    te = df_holds[df_holds["day"] >= train_before_day]
    if len(tr) < 200 or len(te) < 200:
        return {"error": "not enough held sessions on one side of the cut",
                "train": int(len(tr)), "test": int(len(te))}
    Xtr, ytr = featurise(tr), tr["is_fraud"].astype(int).to_numpy()
    Xte, yte = featurise(te), te["is_fraud"].astype(int).to_numpy()
    Xte = Xte.reindex(columns=Xtr.columns, fill_value=0)

    model = HistGradientBoostingClassifier(
        max_iter=250, learning_rate=0.08, max_leaf_nodes=31,
        l2_regularization=1.0, random_state=seed)
    model.fit(Xtr, ytr)
    p = model.predict_proba(Xte)[:, 1]

    base = float(yte.mean())
    rng = np.random.default_rng(seed)
    out = {
        "train_holds": int(len(tr)), "test_holds": int(len(te)),
        "queue_base_rate_pct": round(100 * base, 2),
        "roc_auc": round(float(roc_auc_score(yte, p)), 4),
        "average_precision": round(float(average_precision_score(yte, p)), 4),
        "precision_at_k_pct": {}, "lift_at_k": {},
        "unranked_precision_at_k_pct": {},
    }
    for k in (50, 100, 250, 500, 1000):
        pk = precision_at_k(yte, p, k)
        if pk is None:
            continue
        # unranked baseline: the queue in the order it arrived, averaged over draws
        shuf = [float(yte[rng.permutation(len(yte))[:k]].mean()) for _ in range(200)]
        base_k = 100 * float(np.mean(shuf))
        out["precision_at_k_pct"][k] = pk
        out["unranked_precision_at_k_pct"][k] = round(base_k, 2)
        out["lift_at_k"][k] = round(pk / base_k, 2) if base_k else None

    # How much of the queue can an analyst skip and still see most of the fraud?
    order = np.argsort(-p)
    cum = np.cumsum(yte[order])
    total = max(int(yte.sum()), 1)
    for frac in (0.1, 0.2, 0.3, 0.5):
        kk = max(1, int(len(yte) * frac))
        out.setdefault("fraud_found_by_reviewing_top_pct", {})[int(frac * 100)] = round(
            100 * float(cum[kk - 1]) / total, 2)

    # Permutation importance doubles as a leakage check: if one column carries
    # nearly all the signal, that column is probably an artefact of how the data
    # was generated rather than a property of fraud.
    sub = min(4000, len(Xte))
    pi = permutation_importance(model, Xte.iloc[:sub], yte[:sub], n_repeats=4,
                                random_state=seed, scoring="average_precision",
                                n_jobs=1)
    order_imp = np.argsort(-pi.importances_mean)[:12]
    out["top_features"] = [
        {"feature": str(Xtr.columns[i]),
         "drop_in_avg_precision": round(float(pi.importances_mean[i]), 4)}
        for i in order_imp if pi.importances_mean[i] > 0]
    tot = float(np.clip(pi.importances_mean, 0, None).sum()) or 1.0
    top_share = (float(max(pi.importances_mean, default=0)) / tot)
    out["top_feature_share_of_signal_pct"] = round(100 * top_share, 1)

    # Single-threshold separability check, per numeric column, on the test holds.
    sep = {}
    for c in NUMERIC:
        v = Xte[c].to_numpy()
        m = ~np.isnan(v)
        if m.sum() < 50 or len(set(yte[m])) < 2:
            continue
        pos, neg = v[m & (yte == 1)], v[m & (yte == 0)]
        if len(pos) < 10 or len(neg) < 10:
            continue
        # fraction of fraud above every benign value, and vice versa
        above = float((pos > neg.max()).mean())
        below = float((pos < neg.min()).mean())
        worst = max(above, below)
        if worst > 0.05:
            sep[c] = round(100 * worst, 2)
    out["single_threshold_separable_pct"] = sep
    out["caveat"] = (
        "These sessions were generated from rules, so a tree ensemble can "
        "rediscover the generating process and the precision figures are an "
        "upper bound, not a forecast. What the result supports is the "
        "architectural claim -- the hold queue is highly rankable, so ordering "
        "it is the right move -- and the shape of the recall-versus-review-"
        "effort curve. It does not support a claim about precision on real "
        "traffic.")
    return out
