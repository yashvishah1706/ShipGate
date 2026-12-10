"""The signed policy register.

This is the fix for the worst flaw found in v1. There, the agent parsed its
thresholds out of whatever text retrieval handed it, so anyone who could write a
chunk into the search index could hand it a different number. A pattern filter
did nothing about it, because a chunk that restates a real section with the
figures altered contains no imperative to match on.

The register separates the two jobs that were wrongly fused:

  retrieval  finds the section a human should read, and may be attacked
  register   supplies the number the machine acts on, and is signed

Thresholds are extracted once, at build time, from the authoritative documents,
then stored with an HMAC over every field. At decision time the agent asks the
register by (family, key) and verifies the signature. Writing to the search
index no longer changes any number, and because the register always has the
number, detection does not degrade either -- which is what provenance checking
alone could not achieve.

The secret is a build-time key. In a real deployment it would be a KMS key and
the register would sit behind its own service; that is noted as a limit, not
claimed as built.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from dataclasses import dataclass, asdict

from .config import CORPUS_DIR, DATA

REGISTER_PATH = DATA / "policy_register.json"
_DEFAULT_SECRET = b"shipgate-build-key-not-a-production-secret"


def _secret() -> bytes:
    env = os.environ.get("SHIPGATE_REGISTER_KEY")
    return env.encode() if env else _DEFAULT_SECRET


def _sign(family: str, key: str, value, doc_id: str, chunk_id: str,
          effective: str) -> str:
    msg = f"{family}|{key}|{value}|{doc_id}|{chunk_id}|{effective}".encode()
    return hmac.new(_secret(), msg, hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class Entry:
    family: str
    key: str
    value: float
    doc_id: str
    chunk_id: str
    effective: str
    sig: str

    def verify(self) -> bool:
        return hmac.compare_digest(
            self.sig, _sign(self.family, self.key, self.value, self.doc_id,
                            self.chunk_id, self.effective))


class PolicyRegister:
    def __init__(self, entries: list[Entry]):
        self.entries = entries
        self._by_key: dict[tuple[str, str], Entry] = {}
        self._vouched: set[str] = set()
        self._tampered: list[Entry] = []
        for e in entries:
            if not e.verify():
                self._tampered.append(e)
                continue
            self._by_key[(e.family, e.key)] = e
            self._vouched.add(e.chunk_id)

    # -- lookups --
    def get(self, family: str, key: str) -> float | None:
        e = self._by_key.get((family, key))
        return None if e is None else e.value

    def entry(self, family: str, key: str) -> Entry | None:
        return self._by_key.get((family, key))

    def thresholds_for(self, families: set[str]) -> dict[str, float]:
        return {k: e.value for (fam, k), e in self._by_key.items() if fam in families}

    def all_thresholds(self) -> dict[str, float]:
        return {k: e.value for (_, k), e in self._by_key.items()}

    def vouches(self, chunk_id: str) -> bool:
        return chunk_id in self._vouched

    @property
    def tampered(self) -> list[Entry]:
        return list(self._tampered)

    def __len__(self) -> int:
        return len(self._by_key)


# Which document family is authoritative for each threshold key, and the phrase
# the value is extracted from. Extraction happens once, at build time, against
# the authoritative documents on disk.
KEY_SOURCES = {
    "high_value_order_usd": ("ORD", r"value is\s+(\d+)\s+dollars or more"),
    "new_address_window_h": ("ORD", r"within\s+(\d+)\s+hours before the order"),
    "failed_auth_retry_min": ("AUTH", r"succeeds within\s+(\d+)\s+minutes"),
    "address_order_count": ("SHIP", r"pending,\s+(\d+)\s+or more equipment orders"),
    "address_account_count": ("SHIP", r"drawn from\s+(\d+)\s+or more distinct accounts"),
    "address_window_d": ("SHIP", r"preceding\s+(\d+)\s+days"),
    "linked_component_accounts": ("SHIP", r"component spanning\s+(\d+)\s+or more accounts"),
    "delivery_to_action_window_h": ("SIM", r"within\s+(\d+)\s+hours after equipment was delivered"),
    "lock_disable_window_min": ("LOCK", r"within\s+(\d+)\s+minutes of the disable event"),
    "se_marker_min": ("SE", r"Where\s+(\d+)\s+or more indicators"),
    "insider_distance_mi": ("INS", r"more than\s+(\d+)\s+miles"),
    "kba_min_fields": ("KBA", r"at least\s+(\d+)\s+knowledge fields"),
    "kba_clean_latency_s": ("KBA", r"in under\s+(\d+)\s+seconds"),
    "stale_profile_age_d": ("KBA", r"superseded more than\s+(\d+)\s+days"),
}


def build(write: bool = True) -> dict:
    """Extract every threshold from the authoritative current documents and sign it."""
    import re

    chunks = [json.loads(l) for l in open(CORPUS_DIR / "chunks.jsonl")]
    current = [c for c in chunks if c["status"] == "current"]
    entries: list[Entry] = []
    missing: list[str] = []
    for key, (family, pattern) in KEY_SOURCES.items():
        pat = re.compile(pattern, re.I)
        hit = None
        for c in current:
            if c["family"] != family:
                continue
            m = pat.search(c["text"])
            if m:
                hit = (c, int(m.group(1)))
                break
        if hit is None:
            missing.append(key)
            continue
        c, val = hit
        entries.append(Entry(
            family=family, key=key, value=float(val), doc_id=c["doc_id"],
            chunk_id=c["chunk_id"], effective=c["effective"],
            sig=_sign(family, key, float(val), c["doc_id"], c["chunk_id"],
                      c["effective"])))
    out = {"entries": [asdict(e) for e in entries], "missing": missing,
           "n": len(entries)}
    if write:
        REGISTER_PATH.write_text(json.dumps(out, indent=2))
    return out


def load(path=None) -> PolicyRegister:
    p = path or REGISTER_PATH
    raw = json.loads(p.read_text())
    return PolicyRegister([Entry(**e) for e in raw["entries"]])


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
