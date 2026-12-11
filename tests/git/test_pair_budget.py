"""Acceptance test for M1.5: pairs(n) boundaries and the pair budget.

pairs(0)=0, pairs(1)=0, pairs(2)=1, pairs(50)=1225. The budget raises
ResourceLimit only above its limit: 1,000,000 unique pairs in memory and
5,000,000 total pairs (OD-002 item 11); the test injects small limits.
"""

import pytest

from reposhard.errors import ResourceLimit
from reposhard.pairs import PairBudget, pairs


def test_pairs_boundaries():
    assert pairs(0) == 0
    assert pairs(1) == 0
    assert pairs(2) == 1
    assert pairs(50) == 1225


def test_default_limits():
    budget = PairBudget()
    assert budget.unique_limit == 1000000
    assert budget.total_limit == 5000000


def test_budget_raises_above_unique_limit():
    budget = PairBudget(unique_limit=3, total_limit=100)
    budget.add({"a.py", "b.py"})  # pair (a,b)
    budget.add({"a.py", "c.py"})  # pairs (a,c) new
    budget.add({"b.py", "c.py"})  # pair (b,c) new -> 3 unique, at limit
    with pytest.raises(ResourceLimit):
        budget.add({"a.py", "d.py"})  # would add a 4th unique pair


def test_budget_raises_above_total_limit():
    budget = PairBudget(unique_limit=100, total_limit=2)
    budget.add({"a.py", "b.py"})  # total 1
    budget.add({"a.py", "b.py"})  # total 2, same unique pair
    with pytest.raises(ResourceLimit):
        budget.add({"a.py", "b.py"})  # total 3 > 2


def test_at_limit_does_not_raise():
    budget = PairBudget(unique_limit=1, total_limit=1)
    budget.add({"a.py", "b.py"})  # exactly at both limits
