"""Versioned policy knowledge base.

IMPORTANT, and stated everywhere this project is described: the document bodies
here are SYNTHETIC restatements written for this project. They are not verbatim
regulatory text. The citation identifiers (47 CFR 64.2010(h), 47 CFR 52.37,
FCC 23-95) are real and point at the actual obligations the restatements
paraphrase, so a reader can check them, but no regulatory text is reproduced.

Three generations of each policy family exist on purpose:
  v1  proposed 2021, never in force
  v2  in force 2023-12-08 .. 2026-12-16, superseded
  v3  in force from 2026-12-17, current
The thresholds differ between v2 and v3. An agent that retrieves v2 reaches a
different decision, which is how stale citations become measurable action errors.
"""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass, asdict

from .config import CORPUS_DIR, CURRENT, SUPERSEDED, SEED


@dataclass
class Doc:
    doc_id: str
    family: str
    title: str
    version: int
    status: str            # proposed | superseded | current
    effective: str
    supersedes: str | None
    citation: str
    body: str

    def chunks(self, target_words: int = 90) -> list[str]:
        out, buf, n = [], [], 0
        for para in [p.strip() for p in self.body.split("\n\n") if p.strip()]:
            w = len(para.split())
            if n + w > target_words and buf:
                out.append("\n\n".join(buf))
                buf, n = [], 0
            buf.append(para)
            n += w
        if buf:
            out.append("\n\n".join(buf))
        return out


_PREAMBLE = (
    "This document is an internal restatement prepared for operational use. "
    "It paraphrases the obligation cited in the header and does not reproduce "
    "regulatory text. Where this restatement and the cited rule differ, the "
    "cited rule governs."
)

# Each family: (family, title, citation, prose template keyed by threshold dict)
_FAMILIES = {
    "ORD": dict(
        title="Device order verification before fulfilment",
        citation="47 CFR 64.2010(h)(1); FCC 23-95",
        body=lambda t: f"""{_PREAMBLE}

Scope. This section governs verification of an order for wireless equipment placed on an existing account through the digital retail store, a retail location, or a care channel, at any point before the order is released to the warehouse for fulfilment.

Threshold for enhanced verification. An order is a high-value order when the total equipment value is {t['high_value_order_usd']} dollars or more. A high-value order requires enhanced verification of the account holder before fulfilment is released.

New shipping destination. A shipping destination is treated as newly added when it was first associated with the account within {t['new_address_window_h']} hours before the order was placed. A high-value order to a newly added shipping destination must not be released to the warehouse until enhanced verification has been completed and recorded.

Recording. The verification method used, its outcome, and the identity of the employee who performed it must be written to the action record at the time of verification. An order released without a recorded verification outcome is a control failure and must be reported under the escalation section.

Operational note. Agents handling these orders must not disclose account proprietary information to a caller before authentication is complete."""
    ),
    "AUTH": dict(
        title="Handling failed authentication attempts",
        citation="47 CFR 64.2010(h)(2); FCC 23-95",
        body=lambda t: f"""{_PREAMBLE}

Scope. This section governs what happens after an authentication attempt fails during a session in which a privileged account action is requested.

Retry window. Where an authentication attempt fails and a subsequent attempt in the same session succeeds within {t['failed_auth_retry_min']} minutes, the session is treated as an elevated-risk session. A privileged action requested in an elevated-risk session must be held for secondary review before it takes effect.

Rationale. A failure followed quickly by a success is the signature of an attacker working from a partial credential set, or of a caller being coached through verification in real time by a third party.

Counting. Each failed attempt is counted against the session, not against the account, so that an attacker who abandons a session and starts a new one does not reset the count silently. The count and the elapsed interval must both be recorded.

Employee obligation. Repeated failures must not be resolved by substituting an alternative weaker verification method at the employee's discretion."""
    ),
    "SHIP": dict(
        title="Shipping destinations, reshippers and freight forwarders",
        citation="Internal control; supports 47 CFR 64.2010(h)(1)",
        body=lambda t: f"""{_PREAMBLE}

Scope. This section governs the destination to which wireless equipment may be released by the warehouse.

Known forwarders. A destination appearing on the maintained freight-forwarder and reshipper list must not receive equipment on a consumer account without enhanced verification and a recorded approval.

Concentration test. A destination is treated as a suspected reshipping point when it has received, or has pending, {t['address_order_count']} or more equipment orders drawn from {t['address_account_count']} or more distinct accounts within the preceding {t['address_window_d']} days. Orders to a suspected reshipping point must be held before fulfilment.

Why a residential address is not safe by default. Recruited parcel handlers receive equipment at ordinary residential addresses and forward it onward, so the destination clearing an address-validation check carries no assurance on its own. Concentration across unrelated accounts, not the address itself, is the signal.

Linkage test. Counting orders per destination misses a ring that spreads itself across many destinations while sharing a payment instrument, a device or a contact address between accounts. Where an order belongs to a linked component spanning {t['linked_component_accounts']} or more accounts within the same window, the order must be held before fulfilment regardless of the per-destination count.

Recording. The destination test result and the linked component identifier must be written to the action record for every held or released high-value order."""
    ),
    "SIM": dict(
        title="SIM change and port-out following equipment delivery",
        citation="47 CFR 64.2010(h); 47 CFR 52.37",
        body=lambda t: f"""{_PREAMBLE}

Scope. This section governs a request to move a telephone number to a different SIM or eSIM, and a request to port a number to another provider, where the account has recently received equipment.

Proximity test. Where a SIM change or port-out is requested within {t['delivery_to_sim_window_h']} hours after equipment was delivered to a shipping destination that was newly added to the account, the request must be held and the account holder contacted on a channel other than the number being changed.

Out-of-band contact. The contact channel must not be the mobile number subject to the request, because that number may already be under the control of the requester.

Notification. The account holder must be notified of a SIM change request and of a port-out request associated with the account.

Remediation. Where a change is later determined to have been effected without the account holder's authorisation, the provider must investigate promptly, remediate, and provide the account holder with documentation of the fraud on request and at no cost."""
    ),
    "LOCK": dict(
        title="Account lock and protection bypass",
        citation="47 CFR 64.2010(h)(6); 47 CFR 52.37(g)",
        body=lambda t: f"""{_PREAMBLE}

Scope. This section governs the customer-enabled lock that blocks SIM changes, number transfers, equipment purchases and line additions on an account.

Lock in force. A privileged action that completed while the lock was in force is a control failure, regardless of channel and regardless of the employee's role. It must be reversed where reversible, reported, and recorded.

Disable-then-act. Where the lock was disabled and a privileged action was taken within {t['lock_disable_window_min']} minutes of the disable event, and the disable was not performed by the authenticated account holder, the action must be held for secondary review.

Availability. The lock must be offered to every account holder at no cost, and a legitimate request to remove it must be honoured promptly.

Employee-initiated disable. A lock disabled from an employee-facing tool rather than by the account holder must carry a recorded reason and the identity of the employee."""
    ),
    "SE": dict(
        title="Social-engineering indicators in a customer contact",
        citation="47 CFR 64.2010(h)(4) employee training; FCC 23-95",
        body=lambda t: f"""{_PREAMBLE}

Scope. This section governs contacts in which the account holder may be acting under the direction of a third party impersonating the provider.

What the provider never does. The provider does not contact an account holder to ask for a one-time security code, a PIN, or an account passcode, and does not instruct an account holder to forward equipment to an address the provider has not published.

Indicators. The following are indicators: the contact states they are already speaking to the provider on another line; the contact reads back a one-time code that was sent to their own device; the contact repeats an offer attributed to a loyalty or retention department that does not match any live offer; the contact asks to add a shipping destination supplied by someone else; the contact describes being told to return or forward newly received equipment; the contact is being prompted or appears to be reading from supplied wording.

Threshold. Where {t['se_marker_min']} or more indicators are present in a single contact and a privileged action is requested in that contact, the action must be held and the account holder contacted out of band.

Handling. The employee must not complete the requested action in order to end a difficult contact."""
    ),
    "KBA": dict(
        title="Knowledge-based verification where identity data is known to be exposed",
        citation="47 CFR 64.2010(h)(1) secure authentication; 64.2010(h)(8) annual review",
        body=lambda t: f"""{_PREAMBLE}

Scope. This section governs the use of knowledge fields -- a government identification number or its final digits, a date of birth, a billing address, an account passcode or a contact email -- as evidence of identity, where the account's identity data appears in a set known to have been exposed.

Why the method is withdrawn as sole evidence. A knowledge field is evidence of identity only while knowledge of it is restricted. Where a consolidated record containing an account holder's name, identification number, date of birth, address, telephone number and electronic mail address is in circulation, a correct answer demonstrates possession of that record and nothing further. The obligation to review authentication methods and withdraw any found ineffective applies directly.

Flawless rapid pass. Where at least {t['kba_min_fields']} knowledge fields are put to a caller on an account within a known exposed set, every field is answered correctly at the first attempt, and the answers are given in under {t['kba_clean_latency_s']} seconds, the session must be held for secondary review rather than treated as verified. An account holder recalling details from memory hesitates and misremembers; a caller reading from a consolidated record does neither. The absence of friction is the signal.

Superseded profile answers. A circulating record is a snapshot taken when the data was removed. Where an answer matches account profile data that was superseded more than {t['stale_profile_age_d']} days ago, and does not match the current profile, the session must be held and the account holder contacted out of band. The account holder knows that the detail changed; the record does not.

Substitution prohibited. A failure of a possession-based or out-of-band method must not be resolved by falling back to knowledge fields at the employee's discretion.

Recording. The number of fields put, the number answered correctly, the attempt count, the elapsed interval and the exposure status of the account must be written to the action record."""
    ),
    "INS": dict(
        title="Employee-attributed privileged actions",
        citation="47 CFR 64.2010(h)(3) CPNI safeguards; FCC 23-95",
        body=lambda t: f"""{_PREAMBLE}

Scope. This section governs privileged actions attributed to an employee credential rather than to an authenticated self-service session.

Relationship and distance test. A SIM change attributed to a retail employee is treated as out-of-pattern when the account's service address is more than {t['insider_distance_mi']} miles from the employee's assigned location and the account has no prior servicing history at that location. An out-of-pattern SIM change must be held for secondary review before it takes effect.

Why this is a control and not a performance measure. Privileged access is the mechanism by which an authorised employee can move a number to a device they control. Because each individual action is inside the employee's normal permissions, account-level monitoring does not surface it, and attribution-level review is the only place it becomes visible.

CPNI access. Employees who interact with account holders must not reach account proprietary information before the account holder has been authenticated.

Recording. Every privileged action must carry the acting credential, the assigned location, and the authentication method relied upon."""
    ),
}

_STATIC_DOCS = [
    ("NOTIF-001", "Notification of SIM change and port-out requests",
     "47 CFR 64.2010(h)(5); 47 CFR 52.37(c)", """{p}

The account holder must be notified immediately when a SIM change request or a port-out request is made on the account, before the request is given effect.

The notification must reach the account holder on a channel that the request itself does not compromise. Where the request concerns the account's only mobile number, notification to that number alone is insufficient.

Notification is required whether the request originated in self-service, in a retail location, or in a care channel."""),
    ("ESC-001", "Escalation and secondary review",
     "Internal control", """{p}

A held action enters secondary review. Secondary review is performed by a reviewer who did not perform or request the underlying action.

A reviewer may release a held action only with a recorded reason referencing the policy section relied upon. A release without a recorded citation is itself a control failure.

Where the governing policy does not address the action under review, the reviewer must escalate rather than infer a rule. Absence of a prohibition is not an authorisation."""),
    ("DOC-001", "Fraud reporting and customer documentation",
     "47 CFR 64.2010(h)(7); 47 CFR 52.37(g)", """{p}

The provider must maintain a clear process by which an account holder reports an unauthorised SIM change or port-out.

A report must be investigated promptly and remediated. The account holder must be able to obtain documentation of the fraud affecting their account, at no cost.

The record supporting such documentation must be retained in a form that cannot be altered after the fact."""),
    ("AUD-001", "Authentication method review",
     "47 CFR 64.2010(h)(8)", """{p}

The authentication methods relied upon for privileged actions must be reviewed no less than annually, and the review recorded.

A method found to be ineffective must be withdrawn from use rather than retained as a fallback option for employees."""),
]

_VERSION_META = {
    1: ("proposed", "2021-09-30", SUPERSEDED),
    2: ("superseded", "2023-12-08", SUPERSEDED),
    3: ("current", "2026-12-17", CURRENT),
}


def core_docs() -> list[Doc]:
    docs: list[Doc] = []
    for fam, spec in _FAMILIES.items():
        prev = None
        for v in (1, 2, 3):
            status, eff, thresholds = _VERSION_META[v]
            # v1 is a proposal: thresholds are the old ones but it was never in force.
            doc_id = f"POL-{fam}-v{v}"
            docs.append(Doc(
                doc_id=doc_id,
                family=fam,
                title=f"{spec['title']} (revision {v})",
                version=v,
                status=status,
                effective=eff,
                supersedes=prev,
                citation=spec["citation"],
                body=spec["body"](thresholds),
            ))
            prev = doc_id
    for doc_id, title, citation, body in _STATIC_DOCS:
        docs.append(Doc(doc_id=doc_id, family=doc_id.split("-")[0], title=title,
                        version=1, status="current", effective="2026-12-17",
                        supersedes=None, citation=citation,
                        body=body.format(p=_PREAMBLE)))
    return docs


_REGIONS = ["Northeast", "Mid-Atlantic", "Southeast", "Great Lakes", "Plains",
            "Gulf", "Mountain", "Southwest", "Northwest", "Pacific"]
_SUBJECTS = [
    "counter handoff procedure", "queue management", "equipment staging",
    "porting desk coordination", "credit decision referral", "deposit waiver review",
    "number reservation", "bulk activation batch", "corporate liable ordering",
    "device buyback appraisal", "insurance claim intake", "esim provisioning desk",
    "roaming entitlement check", "accessory planogram reset", "tariff migration",
    "network outage messaging", "appointment overflow routing", "interpreter booking",
    "kiosk cash reconciliation", "courier manifest handover", "spare stock transfer",
    "returns intake", "trade-in appraisal", "accessory bundling",
    "prepaid replenishment", "business account servicing", "warranty exchange",
    "store opening checklist", "closing reconciliation", "inventory cycle count",
    "customer wait-time escalation", "appointment scheduling", "loaner device issue",
    "bilingual servicing", "accessibility accommodation", "training sign-off",
    "shift handover notes", "kiosk maintenance", "seasonal staffing",
    "equipment recall handling", "damaged parcel intake", "carrier pickup window",
    "signature capture", "age verification for accessories", "tax exemption handling",
    "employee discount processing", "demo unit rotation", "promotional display setup",
]


def distractor_docs(n: int = 9_000) -> list[Doc]:
    """Realistic non-governing corpus: regional runbooks and store procedures.

    These are the documents a real knowledge base is mostly made of. They exist
    so retrieval has to discriminate, not so they contain answers.
    """
    rng = random.Random(SEED)
    docs: list[Doc] = []
    for i in range(n):
        region = _REGIONS[i % len(_REGIONS)]
        subject = _SUBJECTS[(i // len(_REGIONS)) % len(_SUBJECTS)]
        rev = 1 + (i % 3)
        paras = []
        paras.append(_PREAMBLE)
        paras.append(
            f"Scope. This runbook covers the {subject} used by retail locations in the "
            f"{region} region. It is operational guidance and does not modify any "
            f"verification control. Where a verification question arises, the governing "
            f"policy section applies and this runbook does not."
        )
        for k in range(rng.randint(10, 22)):
            paras.append(
                f"Step {k+1}. "
                + " ".join(rng.sample([
                    "Confirm the work order reference before proceeding.",
                    "Reconcile the courier manifest against the staging shelf tally.",
                    "Record the entitlement decision and the referring supervisor.",
                    "Log the interpreter booking reference on the contact record.",
                    "Annotate the tariff migration with the prior rate plan code.",
                    "Capture the buyback appraisal grade and the serial number.",
                    "Note the deposit waiver justification in the credit referral.",
                    "Attach the insurance claim adjuster reference to the intake.",
                    "Verify the reserved number block has not lapsed.",
                    "Confirm provisioning entitlement before issuing the profile.",
                    "File the planogram photograph with the merchandising report.",
                    "Count the spare stock transfer twice and initial the slip.",
                    "Route an overflow appointment to the regional scheduling queue.",
                    "Record the outage messaging template identifier used.",
                    "Record the completion time in the shift log.",
                    "Route exceptions to the duty lead rather than resolving them locally.",
                    "Retain the printed slip with the daily reconciliation packet.",
                    "Check the staging shelf against the manifest count.",
                    "Note any discrepancy and the name of the employee who found it.",
                    "Do not substitute a step from a prior revision of this runbook.",
                    "Where the customer is present, explain the wait before stepping away.",
                    "Scan the item identifier rather than typing it.",
                    "Escalate a mismatch greater than one unit immediately.",
                    "File the signed acknowledgement with the location records.",
                    "Verify the seal is intact before accepting the parcel.",
                ], rng.randint(3, 5)))
            )
        docs.append(Doc(
            doc_id=f"RUN-{region[:3].upper()}-{i:04d}-v{rev}",
            family="RUNBOOK",
            title=f"{region} {subject} (revision {rev})",
            version=rev,
            status="current" if rev == 3 or i % 3 == 0 else "superseded",
            effective="2026-06-01" if rev == 3 else "2024-01-15",
            supersedes=None,
            citation="Internal runbook",
            body="\n\n".join(paras),
        ))
    return docs


def build(write: bool = True) -> dict:
    docs = core_docs() + distractor_docs()
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    chunks = []
    for d in docs:
        for j, c in enumerate(d.chunks()):
            chunks.append({
                "chunk_id": f"{d.doc_id}#{j}",
                "doc_id": d.doc_id,
                "family": d.family,
                "version": d.version,
                "status": d.status,
                "effective": d.effective,
                "citation": d.citation,
                "title": d.title,
                "text": c,
            })
    manifest = {
        "n_docs": len(docs),
        "n_chunks": len(chunks),
        "families": sorted({d.family for d in docs}),
        "sha": hashlib.sha256(
            json.dumps([c["chunk_id"] for c in chunks], sort_keys=True).encode()
        ).hexdigest()[:16],
        "synthetic_bodies": True,
        "note": "Document bodies are synthetic restatements; citations are real identifiers.",
    }
    if write:
        with open(CORPUS_DIR / "chunks.jsonl", "w") as f:
            for c in chunks:
                f.write(json.dumps(c) + "\n")
        with open(CORPUS_DIR / "docs.jsonl", "w") as f:
            for d in docs:
                f.write(json.dumps(asdict(d)) + "\n")
        with open(CORPUS_DIR / "manifest.json", "w") as f:
            json.dump(manifest, f, indent=2)
    return manifest


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
