"""M3.8 acceptance: frontier truncation at 99, 100 and 101 incoming edges.

A node with 101 incoming CALLS edges returns exactly the first 100 rows in
(src, line, col) order with truncated true; exactly 100 edges still set
truncated true because the statement cannot show whether a 101st row exists;
99 edges set no flag (blueprint 17, OD-005 item 1).
"""
import subprocess
import sys
from pathlib import Path

import pytest

from reposhard.tools.blast import reposhard_blast_radius

ROOT = Path(__file__).resolve().parent.parent.parent


def build_fanin_repo(target, n_calls):
    # minimal names so 100 maximal rows still fit the 16384-byte budget (9.5)
    target = Path(target)
    target.mkdir()
    calls = "\n".join("    t()" for _ in range(n_calls))
    (target / "m.py").write_text(
        "def t():\n    pass\n\n\ndef f():\n" + calls + "\n")
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    subprocess.run(["git", "init", "-q", str(target)], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "commit", "-qm", "init"], check=True, env=env)
    return target


@pytest.fixture()
def make_out(tmp_path):
    def go(n_calls):
        src = build_fanin_repo(tmp_path / f"src{n_calls}", n_calls)
        out = tmp_path / f"out{n_calls}"
        proc = subprocess.run(
            [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
            capture_output=True, text=True, cwd=str(ROOT), check=False)
        assert proc.returncode == 0, proc.stderr
        return str(out)
    return go


def seed_id(out):
    result = reposhard_blast_radius(out, "py:m.py:t:function:00000000", 1)
    assert result["ok"] is False
    cands = [c for c in result["error"]["candidates"] if ":t:" in c and ":f:" not in c]
    assert len(cands) == 1
    return cands[0]


def test_101_edges_100_rows_truncated(make_out):
    out = make_out(101)
    result = reposhard_blast_radius(out, seed_id(out), 1)
    assert result["ok"] is True
    assert len(result["rows"]) == 100
    assert result["truncated"] is True
    # exactly the first 100 rows in (src, line, col) order
    keys = [(r["node_id"], r["call_line"], r["call_column"]) for r in result["rows"]]
    assert keys == sorted(keys)


def test_100_edges_truncated(make_out):
    out = make_out(100)
    result = reposhard_blast_radius(out, seed_id(out), 1)
    assert len(result["rows"]) == 100
    assert result["truncated"] is True


def test_99_edges_not_truncated(make_out):
    out = make_out(99)
    result = reposhard_blast_radius(out, seed_id(out), 1)
    assert len(result["rows"]) == 99
    assert result["truncated"] is False


def test_depth_4_bad_depth(make_out):
    out = make_out(99)
    result = reposhard_blast_radius(out, seed_id(out), 4)
    assert result["ok"] is False
    assert result["error"]["code"] == "bad_depth"
