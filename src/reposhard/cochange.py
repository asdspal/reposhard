"""Churn and co-change computation (blueprint 7.2, M1.4).

churn_a: number of included commits that touch A, counted on HEAD paths.
count(A,B): number of included commits that touch both A and B; pairs unordered.
weight(A,B) = count / min(churn_a, churn_b); a zero denominator gives 0.
"""

import itertools
from collections import Counter


def churn(included):
    """Counter of path -> number of included commits touching it."""
    out = Counter()
    for files in included:
        for path in files:
            out[path] += 1
    return out


def cochange_counts(included):
    """Counter of unordered (a, b) pairs -> count of commits touching both."""
    out = Counter()
    for files in included:
        for a, b in itertools.combinations(sorted(files), 2):
            out[(a, b)] += 1
    return out


def weight(count, churn_a, churn_b):
    """count / min(churn_a, churn_b); zero denominator gives 0."""
    denom = min(churn_a, churn_b)
    if denom == 0:
        return 0
    return count / denom
