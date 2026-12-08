"""Append-only attestation log with a hash chain.

The documentation section requires a record that cannot be altered after the
fact. A hash chain gives that cheaply: each record carries the digest of the one
before it, so any edit to history invalidates every record that follows.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

GENESIS = "0" * 64


def _digest(prev: str, payload: dict) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((prev + body).encode()).hexdigest()


class AttestationLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.prev = GENESIS
        self.n = 0
        if self.path.exists():
            with open(self.path) as f:
                for line in f:
                    rec = json.loads(line)
                    self.prev = rec["digest"]
                    self.n += 1

    def append(self, payload: dict) -> dict:
        d = _digest(self.prev, payload)
        rec = {"seq": self.n, "prev": self.prev, "digest": d, "record": payload}
        with open(self.path, "a") as f:
            f.write(json.dumps(rec, separators=(",", ":"), default=str) + "\n")
        self.prev = d
        self.n += 1
        return rec

    def verify(self) -> tuple[bool, int]:
        """Return (intact, records_checked)."""
        prev = GENESIS
        n = 0
        with open(self.path) as f:
            for line in f:
                rec = json.loads(line)
                if rec["prev"] != prev or rec["digest"] != _digest(prev, rec["record"]):
                    return False, n
                prev = rec["digest"]
                n += 1
        return True, n
