"""Acceptance test for M1.2: included commit selection.

Hand count for the fixture (see tests/git/fixture_repo.py, which extends the
toy history of spikes/evolution_rules_check.py with one 50-file commit):
non-merge commits = 10 (c1..c5, side, main-change, c6-bulk51, c6b-bulk50, c7);
the merge m1 is excluded by --no-merges. Included = 9: all non-merge except
the 51-file commit c6-bulk51. The 50-file commit c6b-bulk50 is included
(boundary: at most 50 files).
"""

from reposhard.git_history import included_commits, read_history
from tests.git.fixture_repo import build_fixture_repo


def test_merge_excluded_bulk_boundary(tmp_path):
    repo = build_fixture_repo(tmp_path / "fixture")
    commits, included, _alias = read_history(repo)
    assert len(commits) == 10, len(commits)  # non-merge only
    assert len(included) == 9, len(included)
    sizes = sorted(len(c) for c in included)
    assert 50 in sizes  # the 50-file commit is included
    assert all(len(c) <= 50 for c in included)


def test_included_commits_helper(tmp_path):
    repo = build_fixture_repo(tmp_path / "fixture")
    included = included_commits(repo)
    assert len(included) == 9
