"""M4.9: python -m reposhard serve stdio|http subprocess acceptance."""
import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture(scope="module")
def shards(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("serve")
    src = tmp / "src"
    src.mkdir()
    (src / "mod.py").write_text('"""Mod."""\n\n\ndef alpha(x):\n    return x\n')
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    subprocess.run(["git", "init", "-q", str(src)], check=True, env=env)
    subprocess.run(["git", "-C", str(src), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(src), "commit", "-qm", "init"], check=True, env=env)
    out = tmp / "out"
    subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), check=True)
    return str(out)


def run_cli(args, input_text="", timeout=15):
    return subprocess.run(
        [sys.executable, "-m", "reposhard"] + args,
        input=input_text, capture_output=True, text=True, timeout=timeout,
        cwd=str(ROOT), check=False)


INIT = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
LIST = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})


def test_stdio_answers_initialize_and_tools_list(shards):
    proc = run_cli(["serve", "stdio", "--out", shards], input_text=INIT + "\n" + LIST + "\n")
    lines = proc.stdout.splitlines()
    assert len(lines) == 2, proc.stderr[-500:]
    init = json.loads(lines[0])
    assert init["result"]["serverInfo"]["name"] == "reposhard"
    listing = json.loads(lines[1])
    assert len(listing["result"]["tools"]) == 3


def test_missing_out_exits_2_for_both_modes():
    for mode in ("stdio", "http"):
        proc = run_cli(["serve", mode], timeout=5)
        assert proc.returncode == 2, (mode, proc.returncode, proc.stderr[-300:])
        assert "usage" in proc.stderr.lower()


def test_http_answers_initialize_and_tools_list(shards):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    proc = subprocess.Popen(
        [sys.executable, "-m", "reposhard", "serve", "http", "--out", shards, "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(ROOT))
    try:
        deadline = time.monotonic() + 10
        reply = None
        while time.monotonic() < deadline:
            try:
                body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/mcp", data=body.encode(),
                    headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=2) as resp:
                    reply = json.loads(resp.read().decode())
                break
            except (OSError, ValueError):
                time.sleep(0.2)
        assert reply is not None, "server did not answer initialize"
        assert reply["result"]["serverInfo"]["name"] == "reposhard"
        body = LIST
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/mcp", data=body.encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            listing = json.loads(resp.read().decode())
        assert len(listing["result"]["tools"]) == 3
    finally:
        proc.kill()
        proc.wait()


def test_occupied_port_exits_1_with_start_hint(shards):
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    port = blocker.getsockname()[1]
    try:
        proc = run_cli(["serve", "http", "--out", shards, "--port", str(port)], timeout=10)
        assert proc.returncode == 1, (proc.returncode, proc.stderr[-300:])
        assert "hint" in proc.stderr
    finally:
        blocker.close()
