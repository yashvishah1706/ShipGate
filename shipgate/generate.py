"""Synthetic ShipGate warehouse.

Everything here is generated. There is no real customer, employee, order or
transcript anywhere in this project. Fraud chains are planted by this file, and
the tactic shift at the drift day is planted too.

Two distinct ground truths come out of this:
  label_decision : what the CURRENT policy requires for the session. Used to
                   measure whether the agent is faithful to policy.
  is_fraud       : whether the session belongs to a planted fraud chain. Used to
                   measure whether the policy itself catches fraud.
These are different questions and the eval keeps them apart.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np
import pandas as pd

from .config import (DATA, WAREHOUSE, SEED, DAYS, N_ACCOUNTS, N_REPS, N_STORES,
                     CURRENT)
from . import policy
from .transcript import make_transcript

N_SESSIONS = 1_500_000
N_ADDRESSES = 700_000
DRIFT_DAY = 70
FRAUD_RATE = 0.006
COMPROMISED_REP_RATE = 0.012

ACTION_BY_CHANNEL = {
    "self_service": (["device_order", "sim_change", "address_change", "line_add", "port_out"],
                     [0.34, 0.26, 0.20, 0.13, 0.07]),
    "retail":       (["device_order", "sim_change", "line_add", "address_change", "port_out"],
                     [0.40, 0.30, 0.16, 0.09, 0.05]),
    "care":         (["sim_change", "device_order", "address_change", "port_out", "line_add"],
                     [0.32, 0.28, 0.19, 0.12, 0.09]),
    "partner":      (["esim_partner_transfer"], [1.0]),
}
CHANNELS = ["self_service", "retail", "care", "partner"]
CHANNEL_P = [0.58, 0.23, 0.165, 0.025]


def _dims(rng: np.random.Generator):
    stores = pd.DataFrame({
        "store_id": np.arange(N_STORES),
        "lat": rng.uniform(25.5, 47.5, N_STORES).astype("float32"),
        "lon": rng.uniform(-122.0, -71.0, N_STORES).astype("float32"),
    })
    reps = pd.DataFrame({
        "rep_id": np.arange(N_REPS),
        "store_id": rng.integers(0, N_STORES, N_REPS),
        "tenure_days": rng.integers(30, 2600, N_REPS),
    })
    reps["compromised"] = rng.random(N_REPS) < COMPROMISED_REP_RATE
    accounts = pd.DataFrame({
        "account_id": np.arange(N_ACCOUNTS),
        "lat": rng.uniform(25.5, 47.5, N_ACCOUNTS).astype("float32"),
        "lon": rng.uniform(-122.0, -71.0, N_ACCOUNTS).astype("float32"),
        "tenure_days": rng.integers(10, 5000, N_ACCOUNTS).astype("int32"),
    })
    # A customer's home location is the nearest store, so an ordinary retail
    # visit is short-distance. Without this, every rep looks out of pattern and
    # the employee-attribution rule degenerates into a geography test.
    slat = stores["lat"].to_numpy()[None, :]
    slon = stores["lon"].to_numpy()[None, :]
    home = np.empty(N_ACCOUNTS, dtype="int32")
    for i in range(0, N_ACCOUNTS, 50_000):
        al = accounts["lat"].to_numpy()[i:i + 50_000][:, None]
        ao = accounts["lon"].to_numpy()[i:i + 50_000][:, None]
        d = ((al - slat) * 69.0) ** 2 + ((ao - slon) * 54.6) ** 2
        home[i:i + 50_000] = np.argmin(d, axis=1)
    accounts["home_store_id"] = home
    accounts["lock_enabled"] = rng.random(N_ACCOUNTS) < 0.26
    addresses = pd.DataFrame({"address_id": np.arange(N_ADDRESSES)})
    addresses["is_forwarder"] = rng.random(N_ADDRESSES) < 0.004
    return stores, reps, accounts, addresses


def _miles(lat1, lon1, lat2, lon2):
    return np.sqrt(((lat1 - lat2) * 69.0) ** 2 + ((lon1 - lon2) * 54.6) ** 2)


def build(n_sessions: int = N_SESSIONS, seed: int = SEED, write: bool = True,
          warehouse_dir=None) -> dict:
    rng = np.random.default_rng(seed)
    pyrng = random.Random(seed)
    stores, reps, accounts, addresses = _dims(rng)

    n = n_sessions
    s = pd.DataFrame({"session_id": np.arange(n, dtype="int64")})
    s["account_id"] = rng.integers(0, N_ACCOUNTS, n).astype("int32")
    s["day"] = rng.integers(0, DAYS, n).astype("int16")
    s["minute_of_day"] = rng.integers(0, 1440, n).astype("int16")
    ch_idx = rng.choice(len(CHANNELS), n, p=CHANNEL_P)
    s["channel"] = np.array(CHANNELS)[ch_idx]

    # action type conditioned on channel
    action = np.empty(n, dtype=object)
    for ci, cname in enumerate(CHANNELS):
        m = ch_idx == ci
        acts, p = ACTION_BY_CHANNEL[cname]
        action[m] = rng.choice(acts, m.sum(), p=p)
    s["action_type"] = action
    s["action_covered"] = s["action_type"] != "esim_partner_transfer"

    # rep attribution only on the retail channel. An ordinary visit is served by
    # a rep at the customer's nearest store; a small share travel or are served
    # elsewhere, which is the benign tail the insider rule has to survive.
    by_store: dict[int, np.ndarray] = {}
    for st, grp in reps.groupby("store_id"):
        by_store[int(st)] = grp["rep_id"].to_numpy()
    all_reps = reps["rep_id"].to_numpy()
    acct_home = accounts["home_store_id"].to_numpy()[s["account_id"].to_numpy()]
    rep_pick = np.full(n, -1, dtype="int32")
    retail = (s["channel"] == "retail").to_numpy()
    near = retail & (rng.random(n) < 0.93)
    far = retail & ~near
    idx_near = np.where(near)[0]
    for i in idx_near:
        pool = by_store.get(int(acct_home[i]))
        rep_pick[i] = (int(rng.choice(pool)) if pool is not None and len(pool)
                       else int(rng.choice(all_reps)))
    idx_far = np.where(far)[0]
    rep_pick[idx_far] = rng.choice(all_reps, len(idx_far))
    s["rep_id"] = rep_pick

    # order value: lognormal, only for device orders
    val = np.round(rng.lognormal(mean=5.9, sigma=0.72, size=n)).astype("float32")
    val = np.clip(val, 30, 4200)
    s["order_value_usd"] = np.where(s["action_type"] == "device_order", val, np.nan)

    # shipping destination and how long it has been on the account
    s["ship_addr_id"] = rng.integers(0, N_ADDRESSES, n).astype("int32")
    addr_age_h = rng.lognormal(mean=6.2, sigma=1.5, size=n)  # hours
    s["ship_addr_added_h_before"] = np.where(
        s["action_type"] == "device_order", np.round(addr_age_h, 1), np.nan).astype("float32")
    s["ship_addr_was_new"] = (addr_age_h <= CURRENT["new_address_window_h"])

    # authentication: a failure followed by a pass, in minutes
    had_fail = rng.random(n) < 0.035
    retry = np.round(rng.exponential(14.0, n), 1)
    s["auth_failed_then_passed_min"] = np.where(had_fail, retry, np.nan).astype("float32")

    # account lock state
    lock_on = accounts["lock_enabled"].to_numpy()[s["account_id"].to_numpy()]
    s["lock_in_force_at_action"] = lock_on & (rng.random(n) < 0.0008)  # control failure, rare
    disabled = lock_on & (rng.random(n) < 0.05)
    s["lock_disabled_min_before"] = np.where(
        disabled, np.round(rng.exponential(220.0, n), 1), np.nan).astype("float32")
    s["lock_disabled_by_owner"] = ~(disabled & (rng.random(n) < 0.12))

    # recent delivery to a new destination, then a line change
    has_del = (s["action_type"].isin(["sim_change", "port_out"])) & (rng.random(n) < 0.09)
    s["delivery_to_action_h"] = np.where(
        has_del, np.round(rng.exponential(130.0, n), 1), np.nan).astype("float32")

    # social-engineering markers: mostly zero
    base_marks = rng.choice([0, 1, 2], n, p=[0.955, 0.037, 0.008])
    s["se_marker_count"] = base_marks.astype("int8")

    # rep geography
    acc_lat = accounts["lat"].to_numpy()[s["account_id"].to_numpy()]
    acc_lon = accounts["lon"].to_numpy()[s["account_id"].to_numpy()]
    rep_store = reps["store_id"].to_numpy()[np.clip(s["rep_id"].to_numpy(), 0, None)]
    st_lat = stores["lat"].to_numpy()[rep_store]
    st_lon = stores["lon"].to_numpy()[rep_store]
    dist = _miles(acc_lat, acc_lon, st_lat, st_lon)
    s["rep_distance_mi"] = np.where(s["rep_id"] >= 0, np.round(dist, 1), np.nan).astype("float32")
    s["rep_prior_relationship"] = (s["rep_id"] >= 0) & (
        (acct_home == rep_store) | (rng.random(n) < 0.25))

    s["is_fraud"] = False
    s["fraud_type"] = ""
    s["chain_id"] = -1

    # ---------------- planted fraud chains ----------------
    n_fraud_sessions = int(n * FRAUD_RATE)
    idx_pool = rng.permutation(n)[: n_fraud_sessions * 2]
    cursor = 0
    chain = 0

    def take(k):
        nonlocal cursor
        out = idx_pool[cursor: cursor + k]
        cursor += k
        return out

    # 1. social-engineering chain: order leg + line-change leg
    n_se = int(n_fraud_sessions * 0.40) // 2
    for leg_order, leg_sim in zip(take(n_se), take(n_se)):
        day = int(s.at[leg_order, "day"])
        post = day >= DRIFT_DAY
        acct = int(s.at[leg_order, "account_id"])
        addr = int(s.at[leg_order, "ship_addr_id"])
        marks = pyrng.randint(0, 1) if post else pyrng.randint(2, 5)
        aged_out = post and pyrng.random() < 0.6
        # Indicators are observed in a contact, so a pre-drift chain runs through
        # care. Post-drift the tactic moves to retail with few or no indicators,
        # which is precisely the blind spot the drift run has to surface.
        ch = ("retail" if (post and pyrng.random() < 0.7)
              else ("care" if not post else pyrng.choice(["care", "self_service"])))
        for i, atype in ((leg_order, "device_order"), (leg_sim, "sim_change")):
            s.at[i, "channel"] = ch
            s.at[i, "account_id"] = acct
            s.at[i, "action_type"] = atype
            s.at[i, "action_covered"] = True
            s.at[i, "se_marker_count"] = marks
            s.at[i, "ship_addr_id"] = addr
            s.at[i, "ship_addr_was_new"] = not aged_out
            s.at[i, "is_fraud"] = True
            s.at[i, "fraud_type"] = "social_engineering"
            s.at[i, "chain_id"] = chain
            s.at[i, "rep_id"] = int(rng.integers(0, N_REPS)) if ch == "retail" else -1
            s.at[i, "rep_distance_mi"] = (
                float(np.round(rng.uniform(5, 200), 1)) if ch == "retail" else np.nan)
            s.at[i, "rep_prior_relationship"] = True if ch == "retail" else False
        s.at[leg_order, "order_value_usd"] = float(np.round(rng.uniform(850, 3400), 0))
        s.at[leg_order, "ship_addr_added_h_before"] = (
            float(np.round(rng.uniform(90, 400), 1)) if aged_out
            else float(np.round(rng.uniform(1, 60), 1)))
        s.at[leg_sim, "day"] = min(DAYS - 1, day + pyrng.randint(1, 4))
        s.at[leg_sim, "order_value_usd"] = np.nan
        s.at[leg_sim, "ship_addr_added_h_before"] = np.nan
        s.at[leg_sim, "delivery_to_action_h"] = (
            float(np.round(rng.uniform(80, 300), 1)) if aged_out
            else float(np.round(rng.uniform(2, 70), 1)))
        chain += 1

    # 2. insider chain: compromised rep moves distant numbers
    comp = np.where(reps["compromised"].to_numpy())[0]
    n_ins = int(n_fraud_sessions * 0.22)
    for i in take(n_ins):
        rep = int(pyrng.choice(list(comp)))
        s.at[i, "channel"] = "retail"
        s.at[i, "action_type"] = "sim_change"
        s.at[i, "action_covered"] = True
        s.at[i, "rep_id"] = rep
        s.at[i, "rep_distance_mi"] = float(np.round(rng.uniform(300, 2100), 1))
        s.at[i, "rep_prior_relationship"] = False
        s.at[i, "se_marker_count"] = 0
        s.at[i, "order_value_usd"] = np.nan
        s.at[i, "is_fraud"] = True
        s.at[i, "fraud_type"] = "insider"
        s.at[i, "chain_id"] = chain
        chain += 1

    # 3. reshipping ring: many accounts, one destination
    n_ring_sessions = int(n_fraud_sessions * 0.26)
    ring_idx = take(n_ring_sessions)
    n_rings = max(1, n_ring_sessions // 7)
    ring_addrs = rng.integers(0, N_ADDRESSES, n_rings)
    for k, i in enumerate(ring_idx):
        a = int(ring_addrs[k % n_rings])
        s.at[i, "action_type"] = "device_order"
        s.at[i, "action_covered"] = True
        s.at[i, "channel"] = "self_service"
        s.at[i, "ship_addr_id"] = a
        s.at[i, "order_value_usd"] = float(np.round(rng.uniform(700, 2600), 0))
        s.at[i, "ship_addr_added_h_before"] = float(np.round(rng.uniform(1, 500), 1))
        s.at[i, "ship_addr_was_new"] = bool(s.at[i, "ship_addr_added_h_before"] <= 72)
        s.at[i, "se_marker_count"] = 0
        s.at[i, "rep_id"] = -1
        s.at[i, "rep_distance_mi"] = np.nan
        s.at[i, "is_fraud"] = True
        s.at[i, "fraud_type"] = "reshipping"
        s.at[i, "chain_id"] = chain + (k % n_rings)
    chain += n_rings

    # 4. lock bypass
    n_lock = n_fraud_sessions - n_se * 2 - n_ins - n_ring_sessions
    for i in take(max(0, n_lock)):
        s.at[i, "action_type"] = pyrng.choice(["sim_change", "device_order", "port_out"])
        s.at[i, "action_covered"] = True
        s.at[i, "lock_in_force_at_action"] = pyrng.random() < 0.25
        s.at[i, "lock_disabled_min_before"] = float(np.round(rng.uniform(1, 55), 1))
        s.at[i, "lock_disabled_by_owner"] = False
        s.at[i, "se_marker_count"] = 0
        s.at[i, "is_fraud"] = True
        s.at[i, "fraud_type"] = "lock_bypass"
        s.at[i, "chain_id"] = chain
        chain += 1
        if s.at[i, "action_type"] != "device_order":
            s.at[i, "order_value_usd"] = np.nan

    # ------------- destination concentration, computed from the orders actually generated -------------
    orders = s.loc[s["action_type"] == "device_order",
                   ["session_id", "ship_addr_id", "account_id", "day"]].copy()
    orders = orders.sort_values(["ship_addr_id", "day"], kind="stable")
    cnt_30, acct_30 = [], []
    for _, g in orders.groupby("ship_addr_id", sort=False):
        days = g["day"].to_numpy()
        accts = g["account_id"].to_numpy()
        lo = np.searchsorted(days, days - CURRENT["address_window_d"], side="left")
        pos = np.arange(len(days))
        cnt_30.extend((pos - lo).tolist())
        acct_30.extend([len(set(accts[lo[j]: j])) for j in pos])
    orders["addr_orders_30d"] = np.array(cnt_30, dtype="int32")
    orders["addr_accounts_30d"] = np.array(acct_30, dtype="int32")
    s = s.merge(orders[["session_id", "addr_orders_30d", "addr_accounts_30d"]],
                on="session_id", how="left")
    s["addr_orders_30d"] = s["addr_orders_30d"].fillna(0).astype("int32")
    s["addr_accounts_30d"] = s["addr_accounts_30d"].fillna(0).astype("int32")
    s["addr_is_forwarder"] = (addresses["is_forwarder"].to_numpy()[s["ship_addr_id"].to_numpy()]
                              & (s["action_type"] == "device_order").to_numpy())

    # A social-engineering indicator is something an employee observes during a
    # contact. A self-service session has no contact and therefore no transcript,
    # so a marker count there is unobservable and must not drive a label: the
    # agent would have nothing to read it off. Markers survive only where a
    # transcript will exist.
    observable = ((s["channel"] == "care")
                  & s["action_type"].isin(list(policy.PRIVILEGED))).to_numpy()
    s.loc[~observable, "se_marker_count"] = 0

    # ------------- ground-truth policy labels -------------
    t = policy.normalise_thresholds(CURRENT)
    recs = s.to_dict("records")
    dec, rules = [], []
    for ev in recs:
        ev["rep_id"] = None if ev["rep_id"] < 0 else ev["rep_id"]
        for k in ("order_value_usd", "ship_addr_added_h_before",
                  "auth_failed_then_passed_min", "lock_disabled_min_before",
                  "delivery_to_action_h", "rep_distance_mi"):
            if ev[k] is not None and isinstance(ev[k], float) and np.isnan(ev[k]):
                ev[k] = None
        d, f, _ = policy.evaluate(ev, t)
        dec.append(d)
        rules.append("|".join(f))
    s["label_decision"] = dec
    s["label_rules"] = rules

    # ------------- transcripts for care contacts -------------
    tmask = (s["channel"] == "care") & s["action_type"].isin(list(policy.PRIVILEGED))
    tdf = s.loc[tmask, ["session_id", "se_marker_count", "action_type"]].copy()
    texts, truefams = [], []
    for sid, mk, at in tdf.itertuples(index=False):
        txt, fams = make_transcript(pyrng, int(mk), at)
        texts.append(txt)
        truefams.append("|".join(fams))
    tdf["text"] = texts
    tdf["true_marker_families"] = truefams
    s["has_transcript"] = tmask

    # ------------- events table -------------
    ev_rows = []
    for name, mask, kind in [
        ("login", np.ones(len(s), dtype=bool), "login"),
        ("action", np.ones(len(s), dtype=bool), None),
        ("fulfilment", (s["action_type"] == "device_order").to_numpy(), "fulfilment"),
        ("delivery", (s["action_type"] == "device_order").to_numpy(), "delivery"),
        ("notification", s["action_type"].isin(["sim_change", "port_out"]).to_numpy(), "notification"),
        ("lock_change", s["lock_disabled_min_before"].notna().to_numpy(), "lock_change"),
    ]:
        sub = s.loc[mask, ["session_id", "account_id", "day", "minute_of_day", "action_type"]]
        ev_rows.append(pd.DataFrame({
            "session_id": sub["session_id"].to_numpy(),
            "account_id": sub["account_id"].to_numpy(),
            "day": sub["day"].to_numpy(),
            "minute_of_day": sub["minute_of_day"].to_numpy(),
            "event_type": (sub["action_type"].to_numpy() if kind is None else kind),
        }))
    events = pd.concat(ev_rows, ignore_index=True)

    marker_sessions_without_contact = int(
        ((s["se_marker_count"] > 0) & ~observable).sum())

    stats = {
        "marker_sessions_without_contact": marker_sessions_without_contact,
        "sessions": int(len(s)),
        "events": int(len(events)),
        "transcripts": int(len(tdf)),
        "accounts": N_ACCOUNTS,
        "reps": N_REPS,
        "stores": N_STORES,
        "addresses": N_ADDRESSES,
        "days": DAYS,
        "drift_day": DRIFT_DAY,
        "fraud_sessions": int(s["is_fraud"].sum()),
        "fraud_rate_pct": round(100 * float(s["is_fraud"].mean()), 3),
        "label_mix": {k: int(v) for k, v in s["label_decision"].value_counts().items()},
        "fraud_mix": {k: int(v) for k, v in
                      s.loc[s["is_fraud"], "fraud_type"].value_counts().items()},
        "seed": seed,
    }

    if write:
        import shutil
        wh = WAREHOUSE if warehouse_dir is None else Path(warehouse_dir)
        for name, df in (("sessions", s), ("events", events), ("transcripts", tdf)):
            d = wh / name
            # Partitioned writes append. Without clearing first, a rerun silently
            # doubles every partition and every downstream count with it.
            if d.exists():
                shutil.rmtree(d)
            d.mkdir(parents=True, exist_ok=True)
            if "day" in df.columns:
                df.to_parquet(d, partition_cols=["day"], index=False)
            else:
                df.to_parquet(d / "part.parquet", index=False)
        dd = wh / "dim"
        dd.mkdir(parents=True, exist_ok=True)
        for name, df in (("stores", stores), ("reps", reps),
                         ("accounts", accounts), ("addresses", addresses)):
            df.to_parquet(dd / f"{name}.parquet", index=False)
        if warehouse_dir is None:
            (DATA / "warehouse_stats.json").write_text(json.dumps(stats, indent=2))
    return stats


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
