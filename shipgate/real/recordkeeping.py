"""The SIM change record 47 CFR 64.2010(h)(8) requires, computed from ShipGate's data.

(h)(8) lists what a carrier must track and keep for three years: total SIM
change requests, successful, failed, successful fraudulent, the average time to
remediate a fraudulent SIM change, complaints about fraudulent SIM changes, the
authentication measures in place, and when they changed.

Here it is computed over the test warehouse, with ShipGate's decisions applied:
a held request counts as failed (not effectuated); a released request as
successful. "Successful fraudulent" means fraud that ShipGate let through.
Remediation time and complaint counts need a case system this project does not
have; they are reported as not available rather than invented.
"""
from __future__ import annotations

from ..features import connect


def report(days: tuple[int, int] | None = None) -> dict:
    con = connect()
    where = "action_type IN ('sim_change','esim_partner_transfer')"
    if days:
        where += f" AND day BETWEEN {int(days[0])} AND {int(days[1])}"
    r = con.execute(f"""
        SELECT count(*) AS total,
               sum(CASE WHEN label_decision='ALLOW' THEN 1 ELSE 0 END) AS successful,
               sum(CASE WHEN label_decision<>'ALLOW' THEN 1 ELSE 0 END) AS held_or_escalated,
               sum(CASE WHEN label_decision='ALLOW' AND is_fraud THEN 1 ELSE 0 END) AS successful_fraudulent,
               sum(CASE WHEN label_decision<>'ALLOW' AND is_fraud THEN 1 ELSE 0 END) AS fraudulent_stopped,
               sum(CASE WHEN kba_performed THEN 1 ELSE 0 END) AS kba_used,
               min(day) AS first_day, max(day) AS last_day
        FROM sessions WHERE {where}""").fetchall()[0]
    keys = ["total_requests", "successful", "held_or_escalated", "successful_fraudulent",
            "fraudulent_stopped", "requests_using_knowledge_questions", "first_day", "last_day"]
    out = dict(zip(keys, [int(x) if x is not None else None for x in r]))
    out["average_time_to_remediate_fraudulent_change"] = "not available: needs a case-management system"
    out["complaints_about_fraudulent_sim_changes"] = "not available: needs complaint intake"
    out["authentication_measures"] = ["knowledge questions (flagged: 64.2010(h)(1) bars readily available data)",
                                      "one-time passcode", "account lock check", "signed-threshold policy (ShipGate)"]
    out["required_by"] = "47 CFR 64.2010(h)(8); compliance required by 2026-12-17"
    out["retention"] = "3 years"
    out["data"] = "test warehouse (synthetic accounts); the counting is what is being shown"
    return out
