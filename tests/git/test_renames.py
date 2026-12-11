"""Acceptance test for M1.3: renames normalize to HEAD paths.

A file renamed twice (x.py -> y.py -> z.py) appears only under its HEAD path;
a deleted file keeps its node with exists_at_head false. Hand computation:
after the two renames git log -M reports R lines for both steps; the chain
resolution must follow both, not just the last one.
"""

import os

from reposhard.git_history import head_files, normalize_to_head, read_history
from tests.git.fixture_repo import build_fixture_repo, commit, git, write


def test_rename_chain_maps_to_head(tmp_path):
    repo = str(tmp_path / "chain")
    os.makedirs(repo)
    git(repo, "init", "-q", "-b", "main")
    write(repo, "x.py", "def xfn():\n    return 1\n" * 4)
    commit(repo, "add x")
    os.rename(os.path.join(repo, "x.py"), os.path.join(repo, "y.py"))
    commit(repo, "rename x to y")
    os.rename(os.path.join(repo, "y.py"), os.path.join(repo, "z.py"))
    commit(repo, "rename y to z")
    write(repo, "gone.py", "def gone():\n    return 0\n")
    commit(repo, "add gone")
    os.remove(os.path.join(repo, "gone.py"))
    commit(repo, "delete gone")

    _, included, _ = read_history(repo)
    table = normalize_to_head(included, head_files(repo))
    assert "z.py" in table and table["z.py"] is True
    assert "x.py" not in table
    assert "y.py" not in table
    assert table.get("gone.py") is False


def test_fixture_deleted_file(tmp_path):
    repo = build_fixture_repo(tmp_path / "fixture")
    _, included, _ = read_history(repo)
    table = normalize_to_head(included, head_files(repo))
    assert table.get("c.py") is False  # deleted at HEAD
    assert table.get("lib/b.py") is True  # renamed file at its HEAD path
    assert "b.py" not in table
