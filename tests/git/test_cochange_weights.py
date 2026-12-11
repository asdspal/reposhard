"""Acceptance test for M1.4: churn and co-change weights.

Hand computation (blueprint 7.2, spikes/evolution_rules_check.py; the fixture
adds only bulk commits that touch no a/lib/b/c paths, so the toy values hold):
included commits touching a.py: c1, c2, c3, c4, c7 -> churn a = 5.
lib/b.py: c1, c2, c3, c4 -> churn 4. c.py: c1, c4, c5 -> churn 3.
count(a, lib/b) = 4 (c1..c4); weight = 4 / min(5, 4) = 1.0.
count(a, c) = 2 and count(lib/b, c) = 2 (below the storage floor, not stored).
A zero denominator gives weight 0.
"""

from reposhard.cochange import churn, cochange_counts, weight
from reposhard.git_history import read_history
from tests.git.fixture_repo import build_fixture_repo


def test_toy_history_values(tmp_path):
    repo = build_fixture_repo(tmp_path / "fixture")
    _, included, _ = read_history(repo)
    ch = churn(included)
    assert ch["a.py"] == 5, dict(ch)
    assert ch["lib/b.py"] == 4
    assert ch["c.py"] == 3
    pairs = cochange_counts(included)
    assert pairs[("a.py", "lib/b.py")] == 4
    assert pairs[("a.py", "c.py")] == 2
    assert weight(4, 5, 4) == 1.0


def test_zero_denominator():
    assert weight(0, 0, 3) == 0
    assert weight(2, 0, 0) == 0
