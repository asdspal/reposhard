"""M3.12: index and every tool run with the network unavailable (NFR-10).

A sitecustomize.py shim on PYTHONPATH patches socket.socket in every
python process of the tree, including the supervised parse worker, so a
socket opened anywhere fails loudly instead of silently passing.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from reposhard.tools.blast import reposhard_blast_radius
from reposhard.tools.hidden import reposhard_hidden_coupling
from reposhard.tools.orient import reposhard_orient

ROOT = Path(__file__).resolve().parent.parent.parent

SHIM = '''
import socket


def _no_network(*args, **kwargs):
    raise OSError("network access is forbidden in the core path (NFR-10)")


socket.socket = _no_network
socket.create_connection = _no_network
'''


@pytest.fixture()
def shim_dir(tmp_path):
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "sitecustomize.py").write_text(SHIM)
    return shim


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


def test_index_runs_without_network(tmp_path, shim_dir):
    src = build_repo(tmp_path / "src")
    out = tmp_path / "out"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(shim_dir) + os.pathsep + str(ROOT / "src")
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), env=env, check=False)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert (out / "current").exists()


def test_tools_run_without_network(tmp_path, monkeypatch):
    src = build_repo(tmp_path / "src")
    out = str(tmp_path / "out")
    subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", out],
        capture_output=True, text=True, cwd=str(ROOT), check=True)

    def boom(*args, **kwargs):
        raise OSError("network access is forbidden in the core path (NFR-10)")

    import socket
    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    orient = reposhard_orient(out, "alpha", 5)
    assert orient["ok"] is True
    api = next(r for r in orient["rows"] if r["row_kind"] == "PublicAPI")
    assert reposhard_blast_radius(out, api["row_id"], 1)["ok"] is True
    hidden = reposhard_hidden_coupling(out, "pkg/mod.py", 0.0)
    assert hidden["ok"] is True or hidden["error"]["code"] in {"unknown_file"}
