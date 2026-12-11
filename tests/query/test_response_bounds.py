"""M3.10 acceptance: field caps, byte budget, deterministic cuts (blueprint 9.5)."""

from reposhard import bounds
from reposhard.envelope import error, success


def encoded(env):
    from reposhard.bounds import serialize
    return len(serialize(env))


def test_signature_cut_at_240():
    env = success([{"signature": "x" * 300, "depth": 1}], "deps.rl", "ab" * 32, "gen-a-b")
    row = env["rows"][0]
    assert len(row["signature"]) == 240
    assert row["signature"].endswith("...")
    assert row["signature"][:-3] == "x" * 237
    assert env["truncated"] is True


def test_signature_under_limit_untouched():
    env = success([{"signature": "x" * 240}], "deps.rl", "ab" * 32, "gen-a-b")
    assert env["rows"][0]["signature"] == "x" * 240
    assert env["truncated"] is False


def test_summary_cut_at_160():
    env = success([{"summary": "s" * 200}], "skeleton.rl", "ab" * 32, "gen-a-b")
    assert len(env["rows"][0]["summary"]) == 160
    assert env["truncated"] is True


def test_multibyte_utf8_measured_in_bytes():
    # one row of multi-byte characters: cutting by characters would lie about bytes
    row = {"signature": "é" * 100, "depth": 1}
    env = success([row] * 200, "deps.rl", "ab" * 32, "gen-a-b")
    assert encoded(env) <= 16384
    assert env["truncated"] is True
    assert env["count"] == len(env["rows"]) < 200


def test_trailing_rows_dropped_to_fit():
    rows = [{"signature": "sig" + str(i), "padding": "p" * 100} for i in range(200)]
    env = success(rows, "deps.rl", "ab" * 32, "gen-a-b")
    assert encoded(env) <= 16384
    assert env["truncated"] is True
    assert env["count"] == len(env["rows"])
    # rows drop from the tail: the first rows survive in order
    assert env["rows"][0]["signature"] == "sig0"
    sigs = [r["signature"] for r in env["rows"]]
    assert sigs == [f"sig{i}" for i in range(len(sigs))]


def test_error_budget_fix_then_candidates():
    # five candidates of 500+ characters force the 2048-byte error budget:
    # candidates drop from the tail until the envelope fits
    env = error("unknown_symbol", candidates=["py:cand" + str(i) + ":" + "x" * 500 for i in range(5)])
    assert encoded(env) <= 2048
    assert env["truncated"] is True
    assert len(env["error"]["candidates"]) < 5
    # a fitting envelope is not marked truncated
    small = error("unknown_symbol", candidates=["py:cand" + str(i) for i in range(5)])
    assert encoded(small) <= 2048
    assert small["truncated"] is False


def test_fix_cut_at_300():
    env = error("shard_tampered")  # catalogue fixes are short; use the bounds helper directly
    cut, did = bounds.cut_field("f" * 400, 300)
    assert did is True
    assert len(cut) == 300
    assert cut.endswith("...")
    assert encoded(env) <= 2048


def test_candidates_capped_at_five():
    env = error("unknown_symbol", candidates=["a", "b", "c", "d", "e", "f", "g"])
    assert len(env["error"]["candidates"]) == 5
    assert env["truncated"] is True


def test_candidates_at_five_not_truncated():
    env = error("unknown_symbol", candidates=["a", "b", "c", "d", "e"])
    assert len(env["error"]["candidates"]) == 5
    assert env["truncated"] is False


def test_path_never_cut():
    long_path = "pkg/" + "x" * 500 + ".py"
    env = success([{"path": long_path, "signature": "s"}], "skeleton.rl", "ab" * 32, "gen-a-b")
    assert env["rows"][0]["path"] == long_path


def test_count_matches_returned_rows():
    rows = [{"signature": "s", "padding": "p" * 200} for _ in range(100)]
    env = success(rows, "deps.rl", "ab" * 32, "gen-a-b")
    assert env["count"] == len(env["rows"])


# ---- tool-level integration (M3.10 second half) ----
import subprocess
import sys
from pathlib import Path

import pytest

from reposhard.tools.blast import reposhard_blast_radius
from reposhard.tools.hidden import reposhard_hidden_coupling
from reposhard.tools.orient import reposhard_orient

ROOT = Path(__file__).resolve().parent.parent.parent

LONG_SIG_MOD = '''"""Long signature module."""


def wide({args}):
    return 1
'''


def build_long_sig_repo(target):
    args = ", ".join(f"argument_number_{i}" for i in range(20))
    target = Path(target)
    (target / "pkg").mkdir(parents=True)
    (target / "pkg" / "wide.py").write_text(LONG_SIG_MOD.format(args=args))
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    subprocess.run(["git", "init", "-q", str(target)], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "commit", "-qm", "init"], check=True, env=env)
    return target


@pytest.fixture()
def long_indexed(tmp_path):
    src = build_long_sig_repo(tmp_path / "src")
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), check=False)
    assert proc.returncode == 0, proc.stderr
    return str(out)


def test_orient_long_signature_bounded(long_indexed):
    result = reposhard_orient(long_indexed, "wide", 5)
    assert encoded(result) <= 16384
    api = [r for r in result["rows"] if r["row_kind"] == "PublicAPI"]
    assert api, "no PublicAPI row for wide"
    assert len(api[0]["signature"]) == 240
    assert result["truncated"] is True


def test_blast_unknown_symbol_error_bounded(long_indexed):
    result = reposhard_blast_radius(long_indexed, "py:pkg/wide.py:wide:function:00000000", 1)
    assert result["ok"] is False
    assert encoded(result) <= 2048


def test_argument_error_bounded(long_indexed):
    result = reposhard_orient(long_indexed, "x", 0)
    assert encoded(result) <= 2048
    assert result["truncated"] is False


def build_fanout_repo(target):
    """One file co-changing with 55 others at count 3 (51+ edges over the cap)."""
    target = Path(target)
    target.mkdir()
    files = [f"f{i}.py" for i in range(55)]
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}

    def git(*argv):
        subprocess.run(["git", "-C", str(target)] + list(argv), check=True, env=env)

    subprocess.run(["git", "init", "-q", str(target)], check=True, env=env)
    (target / "hub.py").write_text("x = 0\n")
    for f in files:
        (target / f).write_text("x = 0\n")
    git("add", "-A")
    git("commit", "-qm", "init")
    # three rounds; each round touches hub + a slice of at most 49 others
    for round_ in range(3):
        for start in (0, 49):
            group = files[start:start + 49]
            if not group:
                continue
            (target / "hub.py").write_text(f"x = {round_}{start}\n")
            for f in group:
                (target / f).write_text(f"x = {round_}{start}{f}\n")
            git("add", "-A")
            git("commit", "-qm", f"round {round_} slice {start}")
    return target


def test_hidden_row_cap_50_bounded(tmp_path):
    src = build_fanout_repo(tmp_path / "src")
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), check=False)
    assert proc.returncode == 0, proc.stderr
    result = reposhard_hidden_coupling(str(out), "hub.py", 0.0)
    assert result["count"] == 50
    assert len(result["rows"]) == 50
    assert result["truncated"] is True
    assert encoded(result) <= 16384
