"""Real FCC consumer complaints (opendata.fcc.gov, dataset 3xyp-aqkj).

173,590 phone complaints filed with the FCC from 2015 to 2026 under the four
issues closest to account takeover: Number Portability, Privacy, Slamming
(carrier changed without permission) and Cramming (unauthorized charges).
These are real filings with date, state, ZIP and phone type. The FCC dataset
does not include the complaint text, so nothing here reads what people wrote.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

RAW = Path("/home/claude/realdata/raw/fcc_phone_fraud_related.csv")
SHORT = {"Number Portability (keeping your number if you change providers)": "Number portability",
         "Privacy": "Privacy", "Slamming (change of your carrier without permission)": "Slamming",
         "Cramming (unauthorized charges on your phone bill)": "Cramming"}


def summarise(out: Path) -> dict:
    d = pd.read_csv(RAW, dtype={"zip": str})
    d["issue"] = d.issue.map(SHORT)
    d["t"] = pd.to_datetime(d.ticket_created, utc=True)
    d["year"] = d.t.dt.year
    d["month"] = d.t.dt.strftime("%Y-%m")
    wireless = d.method.str.startswith("Wireless", na=False)
    yearly = d.groupby(["year", "issue"]).size().unstack(fill_value=0)
    monthly = d[d.year >= 2024].groupby(["month", "issue"]).size().unstack(fill_value=0)
    states = d[wireless & (d.year >= 2025)].groupby(["state", "issue"]).size().unstack(fill_value=0)
    states = states[states.index.str.fullmatch(r"[A-Z]{2}", na=False)]
    y25 = yearly.loc[2025] if 2025 in yearly.index else None
    y26 = yearly.loc[2026] if 2026 in yearly.index else None
    last_day = d.t.max()
    frac_2026 = (last_day.dayofyear / 365.0) if last_day.year == 2026 else 1.0
    res = {
        "source": "https://opendata.fcc.gov/Consumer/CGB-Consumer-Complaints-Data/3xyp-aqkj",
        "rows": int(len(d)), "first": str(d.t.min().date()), "last": str(last_day.date()),
        "by_issue": d.issue.value_counts().to_dict(),
        "wireless_share_pct": round(100 * wireless.mean(), 1),
        "yearly": {int(y): {k: int(v) for k, v in row.items()} for y, row in yearly.iterrows()},
        "monthly_since_2024": {m: {k: int(v) for k, v in row.items()} for m, row in monthly.iterrows()},
        "states_wireless_since_2025": {s: {k: int(v) for k, v in row.items()} for s, row in states.iterrows()},
        "number_portability_2026_vs_2025": None,
    }
    if y25 is not None and y26 is not None:
        res["number_portability_2026_vs_2025"] = {
            "2025": int(y25["Number portability"]), "2026_to_date": int(y26["Number portability"]),
            "2026_to_date_through": str(last_day.date()),
            "2026_annualised_change_pct": round(100 * (y26["Number portability"] / frac_2026 / y25["Number portability"] - 1), 1)}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    r = summarise(Path(__file__).resolve().parents[2] / "data" / "real" / "fcc_complaints_summary.json")
    print({k: v for k, v in r.items() if k not in ("yearly", "monthly_since_2024", "states_wireless_since_2025")})
    for y, v in r["yearly"].items():
        print(y, v)
