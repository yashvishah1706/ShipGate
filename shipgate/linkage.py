"""Account linkage components.

Per-destination counting misses a ring that spreads itself across many
addresses. What such a ring cannot easily spread is the instrument it pays with
and the device it orders from, so linking accounts that share one and taking
connected components surfaces the ring that the counting rule walks past.

Benign sharing is real -- a household shares a card -- so the component size
threshold has to sit above family-sized groups, and the data has to contain
those groups or the threshold is untested.
"""
from __future__ import annotations

import numpy as np


class UnionFind:
    def __init__(self, n: int):
        self.parent = np.arange(n, dtype="int64")
        self.rank = np.zeros(n, dtype="int8")

    def find(self, x: int) -> int:
        p = self.parent
        root = x
        while p[root] != root:
            root = p[root]
        while p[x] != root:          # path compression
            p[x], x = root, p[x]
        return int(root)

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def components(n_accounts: int, *groupings: np.ndarray) -> np.ndarray:
    """Union accounts that share any identifier, return component id per account.

    Each grouping is an array of length n_accounts holding an identifier.
    Accounts sharing an identifier within a grouping are unioned.
    """
    uf = UnionFind(n_accounts)
    for ids in groupings:
        order = np.argsort(ids, kind="stable")
        sorted_ids = ids[order]
        # walk runs of equal identifier and union each run to its first member
        boundaries = np.flatnonzero(np.diff(sorted_ids)) + 1
        start = 0
        for end in list(boundaries) + [len(sorted_ids)]:
            if end - start > 1:
                first = int(order[start])
                for j in range(start + 1, end):
                    uf.union(first, int(order[j]))
            start = end
    return np.array([uf.find(i) for i in range(n_accounts)], dtype="int64")


def component_account_counts(comp: np.ndarray) -> np.ndarray:
    """For each account, how many accounts sit in its component."""
    uniq, inv, counts = np.unique(comp, return_inverse=True, return_counts=True)
    return counts[inv]
