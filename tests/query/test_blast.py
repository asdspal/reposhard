"""M3.7 acceptance: reposhard_blast_radius on the CLI-indexed deps fixture.

Expected rows are the hand-computed lists in deps_fixture/expected.json
(T-005): pkg/b.py:f gives 8, 11, 12 rows at depths 1, 2, 3; pkg/b.py:K.n at
depth 3 gives 9 rows and no test row.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from reposhard.tools.blast import reposhard_blast_radius

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "deps_fixture"
EXPECTED = json.loads((FIXTURE / "expected.json").read_text())

FIELDS = ["relation", "file", "line", "column", "call_line", "call_column",
          "signature", "depth", "node_id"]


def symbol_id(path, qname):
    for s in EXPECTED["symbols"]:
        if s["file"] == path and s["qualified_name"] == qname:
            return s["id"]
    raise AssertionError(f"{path}:{qname} not in the fixture symbols")


def build_fixture_repo(target):
    target = Path(target)
    target.mkdir()
    for base in ("pkg", "tests"):
        for f in (FIXTURE / base).rglob("*.py"):
            rel = f.relative_to(FIXTURE)
            (target / rel.parent).mkdir(parents=True, exist_ok=True)
            (target / rel).write_text(f.read_text())
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    subprocess.run(["git", "init", "-q", str(target)], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "commit", "-qm", "init"], check=True, env=env)
    return target


@pytest.fixture()
def indexed(tmp_path):
    src = build_fixture_repo(tmp_path / "src")
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), check=False)
    assert proc.returncode == 0, proc.stderr
    return str(out)


def slim(rows):
    return [{k: r[k] for k in FIELDS} for r in rows]


def test_b_f_depths(indexed):
    sid = symbol_id("pkg/b.py", "f")
    want = EXPECTED["blast"]
    d1 = reposhard_blast_radius(indexed, sid, 1)
    assert d1["ok"] is True
    assert len(d1["rows"]) == 8
    assert slim(d1["rows"]) == want["pkg/b.py:f depth 1"]
    d2 = reposhard_blast_radius(indexed, sid, 2)
    assert len(d2["rows"]) == 11
    assert slim(d2["rows"]) == want["pkg/b.py:f depth 1"] + want["pkg/b.py:f depth 2 adds"]
    d3 = reposhard_blast_radius(indexed, sid, 3)
    assert len(d3["rows"]) == 12
    assert slim(d3["rows"]) == (want["pkg/b.py:f depth 1"] + want["pkg/b.py:f depth 2 adds"]
                                + want["pkg/b.py:f depth 3 adds"])


def test_kn_depth3_no_test_row(indexed):
    sid = symbol_id("pkg/b.py", "K.n")
    result = reposhard_blast_radius(indexed, sid, 3)
    assert len(result["rows"]) == 9
    assert slim(result["rows"]) == EXPECTED["blast"]["pkg/b.py:K.n depth 3"]
    assert not any(r["relation"] == "test" for r in result["rows"])


def test_caller_rows_carry_all_fields(indexed):
    sid = symbol_id("pkg/b.py", "f")
    result = reposhard_blast_radius(indexed, sid, 1)
    for row in result["rows"]:
        if row["relation"] == "caller":
            for field in ("file", "line", "column", "signature", "depth",
                          "call_line", "call_column", "node_id"):
                assert row[field] is not None, f"{field} missing in {row}"
        if row["relation"] in ("import", "test"):
            assert row["call_line"] is None and row["call_column"] is None


def test_no_body_key(indexed):
    sid = symbol_id("pkg/b.py", "f")
    result = reposhard_blast_radius(indexed, sid, 3)
    assert "body" not in json.dumps(result).lower() or "body" not in result
    for row in result["rows"]:
        assert "body" not in row


def test_unknown_symbol_with_candidates(indexed):
    result = reposhard_blast_radius(indexed, "py:pkg/b.py:nope:function:00000000", 1)
    assert result["ok"] is False
    assert result["error"]["code"] == "unknown_symbol"
    assert 0 < len(result["error"]["candidates"]) <= 5
    # same qualified name matches nothing, but path class candidates appear
    result = reposhard_blast_radius(indexed, "py:pkg/a.py:call_one:function:00000000", 1)
    cands = result["error"]["candidates"]
    assert any("call_one" in c for c in cands), "stale id: same qualified name is a class-0 candidate"


def test_argument_errors(indexed):
    assert reposhard_blast_radius(indexed, "no-prefix", 1)["error"]["code"] == "unknown_symbol"
    assert reposhard_blast_radius(indexed, "py:pkg/b.py:f", 4)["error"]["code"] == "bad_depth"


def test_shard_identity(indexed):
    sid = symbol_id("pkg/b.py", "f")
    result = reposhard_blast_radius(indexed, sid, 1)
    assert result["shard"]["name"] == "deps.rl"
    assert len(result["shard"]["sha256"]) == 64
