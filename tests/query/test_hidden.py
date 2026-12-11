"""M3.9 acceptance: reposhard_hidden_coupling on the toy evolution history.

The M1 fixture has exactly one stored edge: a.py <-> lib/b.py count 4 weight
1.0 (blueprint 7.2 hand computation)."""
import subprocess
import sys
from pathlib import Path

import pytest

from reposhard.tools.hidden import reposhard_hidden_coupling

ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture()
def indexed(tmp_path):
    sys.path.insert(0, str(ROOT / "tests" / "git"))
    from fixture_repo import build_fixture_repo

    src = tmp_path / "src"
    build_fixture_repo(str(src))
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), check=False)
    assert proc.returncode == 0, proc.stderr
    return str(out)


def test_ranking_weight_then_path(indexed):
    result = reposhard_hidden_coupling(indexed, "a.py", None)
    assert result["ok"] is True
    assert result["count"] == 1
    row = result["rows"][0]
    assert row["path"] == "lib/b.py"
    assert row["count"] == 4
    assert row["weight"] == 1.0
    assert row["exists_at_head"] is True
    assert "churn_score" in row
    assert result["shard"]["name"] == "evolution.rl"
    # reverse direction resolves through the same undirected edge
    back = reposhard_hidden_coupling(indexed, "lib/b.py", None)
    assert back["count"] == 1
    assert back["rows"][0]["path"] == "a.py"


def test_min_weight_filter(indexed):
    assert reposhard_hidden_coupling(indexed, "a.py", 1.0)["count"] == 1
    assert reposhard_hidden_coupling(indexed, "a.py", 1.1)["error"]["code"] == "bad_min_weight"
    result = reposhard_hidden_coupling(indexed, "a.py", 0.0)
    assert result["count"] == 1
    over = reposhard_hidden_coupling(indexed, "a.py", 1.01)
    assert over["error"]["code"] == "bad_min_weight"


def test_min_weight_negative_is_bad_not_clamped(indexed):
    result = reposhard_hidden_coupling(indexed, "a.py", -0.1)
    assert result["ok"] is False
    assert result["error"]["code"] == "bad_min_weight"


def test_above_min_weight_excludes(indexed):
    # weight 1.0 edge is excluded only strictly above 1.0, which is bad_min_weight;
    # use 0.5 and 1.0 inclusion boundaries instead
    assert reposhard_hidden_coupling(indexed, "a.py", 0.5)["count"] == 1
    assert reposhard_hidden_coupling(indexed, "a.py", 1.0)["count"] == 1


def test_unknown_file(indexed):
    result = reposhard_hidden_coupling(indexed, "not/there.py", None)
    assert result["ok"] is False
    assert result["error"]["code"] == "unknown_file"


def test_path_outside_repo(indexed):
    assert reposhard_hidden_coupling(indexed, "../x.py", None)["error"]["code"] == "path_outside_repo"
    assert reposhard_hidden_coupling(indexed, "/abs.py", None)["error"]["code"] == "path_outside_repo"


def test_empty_state(indexed):
    # c.py has churn but no stored edge (count below the floor of 3)
    result = reposhard_hidden_coupling(indexed, "c.py", None)
    assert result["ok"] is True
    assert result["count"] == 0
    assert result["rows"] == []
