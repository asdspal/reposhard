"""Acceptance test for M1.6: spill sorted runs to disk.

A tiny injected memory budget gives the same pair counts as the in-memory
path; an injected disk cap raises ResourceLimit.
"""

import itertools
from collections import Counter

import pytest

from reposhard.errors import ResourceLimit
from reposhard.spill import SpillPairCounter


def reference_counts(commit_file_sets):
    out = Counter()
    for files in commit_file_sets:
        for a, b in itertools.combinations(sorted(files), 2):
            out[(a, b)] += 1
    return dict(out)


def sample_commits():
    commits = []
    for i in range(12):
        # overlapping deterministic file sets produce repeated pairs
        files = {"f{:02d}.py".format((i + k) % 8) for k in range(4)}
        commits.append(files)
    return commits


def test_spilled_counts_equal_in_memory(tmp_path):
    commits = sample_commits()
    counter = SpillPairCounter(temp_dir=str(tmp_path / "spill"), mem_budget_pairs=4)
    for files in commits:
        counter.add(files)
    spilled = counter.finish()
    assert spilled == reference_counts(commits)
    assert counter.runs_written >= 1  # the tiny budget forced at least one run


def test_disk_cap_raises(tmp_path):
    counter = SpillPairCounter(temp_dir=str(tmp_path / "spill"), mem_budget_pairs=1, disk_cap_bytes=200)
    with pytest.raises(ResourceLimit):
        for files in sample_commits():
            counter.add(files)
        counter.finish()


def test_no_spill_under_budget(tmp_path):
    counter = SpillPairCounter(temp_dir=str(tmp_path / "spill"), mem_budget_pairs=100000)
    for files in sample_commits():
        counter.add(files)
    result = counter.finish()
    assert result == reference_counts(sample_commits())
    assert counter.runs_written == 0
