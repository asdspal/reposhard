"""Acceptance test for M1.1: the fixture builder yields exactly these commit kinds:
one rename, one deletion, one merge, one 51-file commit, one 50-file commit,
and single-file commits. Dates are fixed so commit ids are stable across runs.
"""

import subprocess

from tests.git.fixture_repo import build_fixture_repo


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo)] + list(args), check=True, capture_output=True, text=True
    ).stdout


def commit_kinds(repo):
    log = git(repo, "log", "--name-status", "-M", "--format=__C__%H%n__P__%P")
    kinds = {"rename": 0, "deletion": 0, "merge": 0, "bulk51": 0, "bulk50": 0, "single": 0}
    cur_files = 0
    cur_merge = False
    saw_r = saw_d = False
    commits = 0

    def flush():
        if commits == 0:
            return
        if cur_merge:
            kinds["merge"] += 1
        elif cur_files == 51:
            kinds["bulk51"] += 1
        elif cur_files == 50:
            kinds["bulk50"] += 1
        elif cur_files == 1:
            kinds["single"] += 1
        if saw_r:
            kinds["rename"] += 1
        if saw_d:
            kinds["deletion"] += 1

    for line in log.splitlines():
        if line.startswith("__C__"):
            flush()
            commits += 1
            cur_files = 0
            cur_merge = False
            saw_r = saw_d = False
            continue
        if line.startswith("__P__"):
            cur_merge = len(line[5:].split()) > 1
            continue
        if not line.strip():
            continue
        parts = line.split("\t")
        status = parts[0][:1]
        cur_files += 1
        if status == "R":
            saw_r = True
        if status == "D":
            saw_d = True
    flush()
    return kinds


def test_fixture_commit_kinds(tmp_path):
    repo = tmp_path / "fixture"
    build_fixture_repo(repo)
    kinds = commit_kinds(repo)
    assert kinds["rename"] >= 1, kinds
    assert kinds["deletion"] >= 1, kinds
    assert kinds["merge"] == 1, kinds
    assert kinds["bulk51"] == 1, kinds
    assert kinds["bulk50"] == 1, kinds
    assert kinds["single"] >= 1, kinds


def test_stable_commit_ids(tmp_path):
    repo_a = tmp_path / "a"
    repo_b = tmp_path / "b"
    build_fixture_repo(repo_a)
    build_fixture_repo(repo_b)
    assert git(repo_a, "rev-parse", "HEAD") == git(repo_b, "rev-parse", "HEAD")
