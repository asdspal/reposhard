"""M3.11/T-007 acceptance: every envelope carries shard name, sha256 and
generation; hashes equal the manifest; null only when no shard was opened."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from reposhard.tools.blast import reposhard_blast_radius
from reposhard.tools.hidden import reposhard_hidden_coupling
from reposhard.tools.orient import reposhard_orient

ROOT = Path(__file__).resolve().parent.parent.parent


def build_repo(target):
    target = Path(target)
    (target / "pkg").mkdir(parents=True)
    (target / "pkg" / "mod.py").write_text('"""Mod."""\n\n\ndef alpha(x):\n    return x\n')
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    subprocess.run(["git", "init", "-q", str(target)], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "commit", "-qm", "init"], check=True, env=env)
    return target


@pytest.fixture()
def indexed(tmp_path):
    src = build_repo(tmp_path / "src")
    out = tmp_path / "out"
    subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), check=True)
    return str(out)


def manifest(out):
    generation = (Path(out) / "current").read_text().strip()
    return json.loads((Path(out) / "generations" / generation / "manifest.json").read_text())


def check_identity(env, man, shard_name):
    shard = env["shard"]
    assert shard["name"] == shard_name
    assert shard["generation"] == man["generation"]
    assert shard["sha256"] == man["shards"][shard_name]["sha256"]


def test_success_envelopes_carry_manifest_identity(indexed):
    man = manifest(indexed)
    check_identity(reposhard_orient(indexed, "alpha", 5), man, "skeleton.rl")
    check_identity(reposhard_hidden_coupling(indexed, "pkg/mod.py", 0.0), man, "evolution.rl")
    orient = reposhard_orient(indexed, "alpha", 5)
    api = next(r for r in orient["rows"] if r["row_kind"] == "PublicAPI")
    check_identity(reposhard_blast_radius(indexed, api["row_id"], 1), man, "deps.rl")


def test_unknown_symbol_carries_the_opened_shard(indexed):
    # the seed lookup opened deps.rl, so the error envelope is not null (9.3)
    man = manifest(indexed)
    env = reposhard_blast_radius(indexed, "py:pkg/mod.py:alpha:function:00000000", 1)
    assert env["ok"] is False
    assert env["error"]["code"] == "unknown_symbol"
    check_identity(env, man, "deps.rl")


def test_unknown_file_carries_the_opened_shard(indexed):
    man = manifest(indexed)
    env = reposhard_hidden_coupling(indexed, "not/there.py", 0.0)
    assert env["error"]["code"] == "unknown_file"
    check_identity(env, man, "evolution.rl")


def test_argument_errors_are_null(indexed):
    for env in (
        reposhard_orient(indexed, "x", 0),
        reposhard_orient(indexed, "", 5),
        reposhard_blast_radius(indexed, "py:x", 4),
        reposhard_hidden_coupling(indexed, "a.py", -1.0),
    ):
        assert env["shard"] == {"name": None, "sha256": None, "generation": None}, env["error"]["code"]


def test_readpath_failures_are_envelopes_not_exceptions(indexed):
    # an in-place edit of the active generation returns shard_tampered as an envelope
    man = manifest(indexed)
    shard = Path(indexed) / "generations" / man["generation"] / "evolution.rl"
    with open(shard, "ab") as fh:
        fh.write(b"x")
    env = reposhard_orient(indexed, "alpha", 5)
    assert env["ok"] is False
    assert env["error"]["code"] == "shard_tampered"
    assert env["shard"] == {"name": None, "sha256": None, "generation": None}
    env = reposhard_hidden_coupling(indexed, "pkg/mod.py", 0.0)
    assert env["error"]["code"] == "shard_tampered"


def test_no_current_generation_envelope(tmp_path):
    out = tmp_path / "empty"
    out.mkdir()
    env = reposhard_orient(str(out), "alpha", 5)
    assert env["ok"] is False
    assert env["error"]["code"] == "no_current_generation"
