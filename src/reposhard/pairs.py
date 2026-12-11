"""Pair counting and budgets (OD-002 item 11, OD-003 item 15, blueprint 7.4).

pairs(n) counts the unordered pairs of an n-file commit. PairBudget enforces
the in-memory unique-pair limit and the total-pair limit; add() checks the
potential count before adding and raises ResourceLimit.
"""

from reposhard.errors import ResourceLimit


def pairs(n):
    """Unordered pairs in a set of n files."""
    return n * (n - 1) // 2


class PairBudget:
    """In-memory pair budget: unique pairs and total pair observations."""

    def __init__(self, unique_limit=1000000, total_limit=5000000):
        self.unique_limit = unique_limit
        self.total_limit = total_limit
        self.counts = {}
        self.total = 0

    def add(self, commit_files):
        """Add one commit's file set. Raises ResourceLimit before exceeding."""
        files = sorted(commit_files)
        new_pairs = []
        for i, a in enumerate(files):
            for b in files[i + 1:]:
                new_pairs.append((a, b))
        new_unique = sum(1 for p in new_pairs if p not in self.counts)
        if len(self.counts) + new_unique > self.unique_limit:
            raise ResourceLimit(
                "unique pair budget exceeded: {} + {} > {}".format(
                    len(self.counts), new_unique, self.unique_limit))
        if self.total + len(new_pairs) > self.total_limit:
            raise ResourceLimit(
                "total pair budget exceeded: {} + {} > {}".format(
                    self.total, len(new_pairs), self.total_limit))
        for pair in new_pairs:
            self.counts[pair] = self.counts.get(pair, 0) + 1
        self.total += len(new_pairs)
