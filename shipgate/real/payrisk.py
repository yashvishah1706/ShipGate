"""Payment-fraud risk model on real data: IEEE-CIS (Vesta) e-commerce transactions.

590,540 real card-not-present transactions, 20,663 labelled fraud, with device
and identity fields for 144,233. Kaggle competition data (ieee-fraud-detection),
used under its competition rules; it is not redistributed with this repository.

Evaluation is out of time: train on the first 75% of the timeline, test on the
last 25%, so the model is always scored on transactions after everything it saw
-- the way it would be used. Reported at fixed review budgets, because a fraud
team works a queue of a given size, not a threshold.

The linkage experiment asks the question ShipGate's linkage rule rests on, on
real data: do transactions that share payment instruments, addresses, e-mail
domains and devices form groups whose size predicts fraud?
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

IEEE = Path("/home/claude/realdata/ieee")
CAT = ["ProductCD", "card4", "card6", "P_emaildomain", "R_emaildomain", "M1", "M2", "M3", "M4", "M5",
       "M6", "M7", "M8", "M9", "DeviceType", "DeviceInfo", "id_12", "id_15", "id_16", "id_23", "id_27",
       "id_28", "id_29", "id_30", "id_31", "id_33", "id_34", "id_35", "id_36", "id_37", "id_38"]


class UF:
    def __init__(self, n):
        self.p = np.arange(n)

    def find(self, a):
        p = self.p
        r = a
        while p[r] != r:
            r = p[r]
        while p[a] != r:
            p[a], a = r, p[a]
        return r

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def load() -> pd.DataFrame:
    tx = pd.read_parquet(IEEE / "train_transaction.parquet")
    idn = pd.read_parquet(IEEE / "train_identity.parquet")
    d = tx.merge(idn, on="TransactionID", how="left").sort_values("TransactionDT").reset_index(drop=True)
    for c in d.columns:
        if d[c].dtype == "float64":
            d[c] = d[c].astype("float32")
    d["day"] = (d.TransactionDT // 86400).astype(int)
    d["hour"] = ((d.TransactionDT // 3600) % 24).astype("int8")
    d["cents"] = (d.TransactionAmt - np.floor(d.TransactionAmt)).astype("float32")
    # A card holder: card number fields + billing zip + account-open day. A
    # common reconstruction from the competition: D1 counts days since the card
    # was first seen, so day - D1 is constant for one card.
    d["card_key"] = (d.card1.astype(str) + "_" + d.card2.astype(str) + "_" + d.addr1.astype(str)
                     + "_" + (d.day - d.D1.fillna(-999)).astype(str))
    return d


def linkage(d: pd.DataFrame) -> pd.Series:
    """Union card holders that share an e-mail domain+billing zip pair with a
    device, or a device fingerprint string: the real-data analogue of ShipGate's
    shared-instrument / shared-device linkage. Common values (a popular phone
    model, gmail.com) are not links, so only values seen on <= 20 card holders
    join anything."""
    keys = pd.factorize(d.card_key)[0]
    uf = UF(keys.max() + 1)
    dev = d.DeviceInfo.astype(str) + "|" + d.id_31.astype(str) + "|" + d.id_33.astype(str) + "|" + d.id_30.astype(str)
    em = d.P_emaildomain.astype(str) + "|" + d.addr1.astype(str) + "|" + d.dist1.astype(str)
    for col, valid in ((dev, d.DeviceInfo.notna() & d.id_33.notna()), (em, d.P_emaildomain.notna() & d.dist1.notna())):
        sub = pd.DataFrame({"v": col[valid], "k": keys[valid.to_numpy()]}).drop_duplicates()
        sizes = sub.groupby("v").k.transform("nunique")
        sub = sub[(sizes > 1) & (sizes <= 20)]
        for _, grp in sub.groupby("v").k:
            ks = grp.to_numpy()
            for b in ks[1:]:
                uf.union(ks[0], b)
    roots = np.array([uf.find(k) for k in range(keys.max() + 1)])
    comp = roots[keys]
    holders = pd.Series(keys).groupby(comp).nunique()
    return pd.Series(comp).map(holders).to_numpy()


def budgets(y, s, amt):
    order = np.argsort(-s)
    out = {}
    for b in (0.005, 0.01, 0.02, 0.05):
        k = int(len(s) * b)
        top = order[:k]
        out[f"review_{b*100:g}pct"] = {
            "fraud_recall_pct": round(100 * y[top].sum() / y.sum(), 2),
            "precision_pct": round(100 * y[top].mean(), 2),
            "fraud_dollars_caught_pct": round(100 * (amt[top] * y[top]).sum() / (amt * y).sum(), 2)}
    return out


def run(out_dir: Path) -> dict:
    t0 = time.time()
    d = load()
    d["link_holders"] = linkage(d)
    cut = int(len(d) * 0.75)
    train, test = d.iloc[:cut].copy(), d.iloc[cut:].copy()
    # frequency encodings from the training period only: no look-ahead
    for c in ("card_key", "card1", "addr1", "P_emaildomain", "DeviceInfo"):
        f = train[c].value_counts()
        train[c + "_freq"] = train[c].map(f).fillna(0).astype("float32")
        test[c + "_freq"] = test[c].map(f).fillna(0).astype("float32")
    drop = {"TransactionID", "isFraud", "TransactionDT", "day", "card_key"}
    feats = [c for c in train.columns if c not in drop]
    for c in CAT:
        cats = pd.Categorical(train[c].astype(str)).categories
        train[c] = pd.Categorical(train[c].astype(str), categories=cats)
        test[c] = pd.Categorical(test[c].astype(str), categories=cats)
    params = dict(objective="binary", learning_rate=0.05, num_leaves=256, min_child_samples=100,
                  feature_fraction=0.4, bagging_fraction=0.8, bagging_freq=1, lambda_l2=1.0,
                  max_cat_to_onehot=8, verbose=-1, num_threads=2, seed=7)
    ytr, yte = train.isFraud.to_numpy(), test.isFraud.to_numpy()

    def fit(cols, rounds=600):
        m = lgb.train(params, lgb.Dataset(train[cols], ytr, categorical_feature=[c for c in CAT if c in cols]),
                      num_boost_round=rounds)
        return m, m.predict(test[cols])

    res = {"source": "IEEE-CIS Fraud Detection (Kaggle, Vesta), train_transaction + train_identity",
           "transactions": int(len(d)), "fraud": int(d.isFraud.sum()),
           "fraud_rate_pct": round(100 * d.isFraud.mean(), 3),
           "with_identity_fields": int(d.id_01.notna().sum()),
           "split": "out of time: first 75% train, last 25% test",
           "train_rows": int(len(train)), "test_rows": int(len(test)),
           "test_days": [int(test.day.min()), int(test.day.max())]}
    m_full, s_full = fit(feats)
    no_link = [c for c in feats if c != "link_holders"]
    _, s_nolink = fit(no_link)
    amt_only = ["TransactionAmt", "ProductCD", "card4", "card6"]
    _, s_base = fit(amt_only, rounds=200)
    amt = test.TransactionAmt.to_numpy()
    for name, s in (("model", s_full), ("model_without_linkage", s_nolink), ("baseline_amount_and_card_type", s_base)):
        res[name] = {"roc_auc": round(float(roc_auc_score(yte, s)), 4),
                     "pr_auc": round(float(average_precision_score(yte, s)), 4), **budgets(yte, s, amt)}
    # stability across the test period: AUC per ~2-week block
    blocks = pd.qcut(test.day, 4, labels=False)
    res["model"]["roc_auc_by_test_block"] = [round(float(roc_auc_score(yte[blocks == b], s_full[blocks == b])), 4)
                                            for b in range(4)]
    # linkage on real data: fraud rate by component size (card holders linked)
    lk = pd.DataFrame({"h": d.link_holders, "y": d.isFraud})
    bins = pd.cut(lk.h, [0, 1, 2, 4, 9, 20, 10**9], labels=["1", "2", "3-4", "5-9", "10-20", ">20"])
    res["linkage_fraud_rate_by_component_size"] = {
        str(k): {"transactions": int(v.size), "fraud_rate_pct": round(100 * v.mean(), 2)}
        for k, v in lk.groupby(bins, observed=True).y}
    imp = pd.Series(m_full.feature_importance("gain"), index=feats).sort_values(ascending=False)
    res["top_features_by_gain"] = [{"feature": k, "gain_share_pct": round(100 * v / imp.sum(), 2)}
                                   for k, v in imp.head(12).items()]
    res["train_seconds"] = round(time.time() - t0, 1)

    out_dir.mkdir(parents=True, exist_ok=True)
    m_full.save_model(str(out_dir / "payrisk_lgbm.txt"))
    # a scored sample of test transactions, with per-feature contributions,
    # for the console (only derived fields: no raw identity columns)
    rng = np.random.default_rng(3)
    idx = np.concatenate([np.where(yte == 1)[0][:600], rng.choice(np.where(yte == 0)[0], 2400, replace=False)])
    contrib = m_full.predict(test.iloc[idx][feats], pred_contrib=True)
    rows = []
    for j, i in enumerate(idx):
        c = contrib[j][:-1]
        top = np.argsort(-np.abs(c))[:5]
        r = test.iloc[i]
        rows.append({"id": int(r.TransactionID), "day": int(r.day), "hour": int(r.hour),
                     "amount_usd": round(float(r.TransactionAmt), 2), "product": str(r.ProductCD),
                     "card_network": str(r.card4), "card_type": str(r.card6),
                     "email_domain": str(r.P_emaildomain), "device": str(r.DeviceType),
                     "linked_holders": int(r.link_holders), "score": round(float(s_full[i]), 4),
                     "is_fraud": int(yte[i]),
                     "reasons": [{"feature": feats[t], "push": round(float(c[t]), 3)} for t in top]})
    rows.sort(key=lambda x: -x["score"])
    (out_dir / "payrisk_sample.json").write_text(json.dumps(rows))
    return res


if __name__ == "__main__":
    import sys
    root = Path(__file__).resolve().parents[2]
    r = run(root / "data" / "real")
    (root / "results" / "real_payrisk.json").write_text(json.dumps(r, indent=2))
    print(json.dumps(r, indent=2))


def export_rings(out: Path, n_rings: int = 40) -> dict:
    """Real linked groups for the console's 3D view: card holders (nodes) joined
    by a shared device fingerprint or e-mail/zip/distance pair (edges)."""
    d = load()
    keys = pd.factorize(d.card_key)[0]
    d["k"] = keys
    dev = d.DeviceInfo.astype(str) + "|" + d.id_31.astype(str) + "|" + d.id_33.astype(str) + "|" + d.id_30.astype(str)
    em = d.P_emaildomain.astype(str) + "|" + d.addr1.astype(str) + "|" + d.dist1.astype(str)
    edges = []
    uf = UF(keys.max() + 1)
    for kind, col, valid in (("device", dev, d.DeviceInfo.notna() & d.id_33.notna()),
                             ("email+zip", em, d.P_emaildomain.notna() & d.dist1.notna())):
        sub = pd.DataFrame({"v": col[valid], "k": keys[valid.to_numpy()]}).drop_duplicates()
        sizes = sub.groupby("v").k.transform("nunique")
        sub = sub[(sizes > 1) & (sizes <= 20)]
        for _, grp in sub.groupby("v").k:
            ks = grp.to_numpy()
            for b in ks[1:]:
                uf.union(ks[0], b)
                edges.append((int(ks[0]), int(b), kind))
    root = np.array([uf.find(k) for k in range(keys.max() + 1)])
    holder = d.groupby("k").agg(tx=("isFraud", "size"), fraud=("isFraud", "sum"),
                                amount=("TransactionAmt", "sum"), net=("card4", "first"),
                                email=("P_emaildomain", "first"))
    holder["root"] = root[holder.index]
    size = holder.groupby("root").size()
    fraud_any = holder.groupby("root").fraud.sum()
    cand = size[(size >= 6) & (size <= 18)].index
    with_fraud = [r for r in cand if fraud_any[r] > 0]
    clean = [r for r in cand if fraud_any[r] == 0]
    rng = np.random.default_rng(5)
    pick = list(rng.choice(with_fraud, min(n_rings * 3 // 4, len(with_fraud)), replace=False)) + \
        list(rng.choice(clean, min(n_rings // 4, len(clean)), replace=False))
    rings = []
    for r in pick:
        members = holder[holder.root == r]
        mset = set(members.index)
        e = [{"a": a, "b": b, "via": v} for a, b, v in edges if a in mset and b in mset]
        rings.append({"id": int(r), "holders": len(members),
                      "fraud_transactions": int(members.fraud.sum()),
                      "transactions": int(members.tx.sum()),
                      "nodes": [{"id": int(i), "tx": int(m.tx), "fraud": int(m.fraud),
                                 "amount": round(float(m.amount), 2), "network": str(m.net),
                                 "email": str(m.email)} for i, m in members.iterrows()],
                      "edges": e})
    rings.sort(key=lambda x: -x["fraud_transactions"])
    out.write_text(json.dumps(rings))
    return {"rings": len(rings), "with_fraud": sum(r["fraud_transactions"] > 0 for r in rings)}
