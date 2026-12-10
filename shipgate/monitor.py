"""Matured-outcome drift monitor.

v1 showed the failure and did not catch it: after the tactic shift, recall on one
fraud family halved while the hold rate moved by a tenth of a point. A dashboard
watching the hold rate would never have noticed.

This monitors the thing that actually moved. Confirmed fraud arrives after a
delay, so on any given day the monitor can only see outcomes that have matured.
It tracks recall over a trailing window of matured sessions and alerts when it
breaks a control limit fitted on a clean baseline period. The alert day and the
delay from the real shift are both reported, because a monitor that fires late
is worth knowing about precisely.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LABEL_DELAY_D = 14
WINDOW_D = 21
BASELINE_END_D = 45
SIGMA = 3.0


def _cusum(series: np.ndarray, target: float, k: float, h: float) -> int | None:
    """One-sided lower CUSUM. Returns the index where the chart signals.

    A three-sigma rule is the wrong instrument here. The baseline period has
    almost no variance, so the sigma estimate collapses and the limit degenerates
    to the baseline itself: any dip at all signals, and the chart is useless. A
    CUSUM accumulates small shortfalls instead, so it needs no variance estimate
    and it is designed for exactly this -- a sustained shift of modest size.
    """
    c = 0.0
    for i, v in enumerate(series):
        c = max(0.0, c + (target - v - k))
        if c > h:
            return i
    return None


def run(df: pd.DataFrame, shift_day: int | None = None,
        label_delay: int = LABEL_DELAY_D, window: int = WINDOW_D,
        baseline_end: int = BASELINE_END_D,
        cusum_k: float = 1.0, cusum_h: float = 4.0) -> dict:
    """df needs columns: day, is_fraud, label_decision."""
    d = df[["day", "is_fraud", "label_decision"]].copy()
    d["held"] = d["label_decision"] == "HOLD"
    max_day = int(d["day"].max())

    series = []
    for today in range(window + label_delay, max_day + 1):
        # only outcomes old enough to have matured are visible today
        lo, hi = today - label_delay - window, today - label_delay
        w = d[(d["day"] >= lo) & (d["day"] < hi)]
        fr = w[w["is_fraud"]]
        if len(fr) < 25:
            continue
        series.append({
            "day": today,
            "matured_window": [lo, hi],
            "recall_pct": round(100 * float(fr["held"].mean()), 3),
            "hold_rate_pct": round(100 * float(w["held"].mean()), 3),
            "fraud_in_window": int(len(fr)),
        })
    s = pd.DataFrame(series)
    if s.empty:
        return {"error": "no windows had enough matured fraud to measure"}

    base = s[s["day"] <= baseline_end]
    if len(base) < 5:
        base = s.head(max(5, len(s) // 4))

    rec = s["recall_pct"].to_numpy()
    rec_target = float(base["recall_pct"].mean())
    i_rec = _cusum(rec, rec_target, cusum_k, cusum_h)
    alert_day = int(s["day"].iloc[i_rec]) if i_rec is not None else None

    # The same chart, on the metric a dashboard would actually show. Run both
    # directions, because a hold rate can drift either way.
    hr = s["hold_rate_pct"].to_numpy()
    hr_target = float(base["hold_rate_pct"].mean())
    i_lo = _cusum(hr, hr_target, 0.15, 0.6)
    i_hi = _cusum(-hr, -hr_target, 0.15, 0.6)
    i_hr = min([i for i in (i_lo, i_hi) if i is not None], default=None)
    hr_day = int(s["day"].iloc[i_hr]) if i_hr is not None else None

    out = {
        "method": "one-sided CUSUM on recall over matured outcomes",
        "label_delay_days": label_delay, "window_days": window,
        "baseline_days": [int(s["day"].min()), baseline_end],
        "cusum_k_pct": cusum_k, "cusum_h_pct": cusum_h,
        "baseline_recall_pct": round(rec_target, 3),
        "baseline_recall_sd": round(float(base["recall_pct"].std(ddof=1) or 0.0), 4),
        "alert_day": alert_day,
        "recall_at_alert_pct": (round(float(s["recall_pct"].iloc[i_rec]), 3)
                                if i_rec is not None else None),
        "min_recall_pct": round(float(s["recall_pct"].min()), 3),
        "final_recall_pct": round(float(s["recall_pct"].iloc[-1]), 3),
        "surface_metric": {
            "name": "hold rate",
            "baseline_pct": round(hr_target, 3),
            "observed_range_pct": [round(float(hr.min()), 3), round(float(hr.max()), 3)],
            "cusum_alert_day": hr_day,
        },
        "series": series,
    }
    if shift_day is not None:
        out["actual_shift_day"] = shift_day
        out["detection_delay_days"] = (alert_day - shift_day) if alert_day else None
        out["delay_explained"] = (
            f"{label_delay} days of any delay is the label delay and up to {window} "
            "more is the trailing window filling with post-shift sessions. The "
            "monitor cannot see an outcome before it exists, so this is close to "
            "the floor for an outcome-based monitor at this label delay.")
        if hr_day is not None:
            out["surface_metric"]["verdict"] = (
                "fires BEFORE the shift, so it is a false alarm, not detection"
                if hr_day < shift_day else
                f"fires at day {hr_day}, {hr_day - shift_day} days after the shift")
        else:
            out["surface_metric"]["verdict"] = "never fires"
    return out
