"""M4.11: one test per failure row of blueprint 14.3.

Most rows pass on first run because M4.1-M4.10 built the behaviours; this
file is the consolidation the milestone gate reads, and any regression in
one row names its test here.
"""
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture(scope="module")
def shards(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("frows")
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


def run_stdio(lines, shards):
    payload = "".join(line + "\n" for line in lines)
    return subprocess.run(
        [sys.executable, "-m", "reposhard", "serve", "stdio", "--out", shards],
        input=payload, capture_output=True, text=True, timeout=20,
        cwd=str(ROOT), check=False)


def test_host_unavailable_exits_1_with_start_hint(shards):
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    port = blocker.getsockname()[1]
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "reposhard", "serve", "http",
             "--out", shards, "--port", str(port)],
            capture_output=True, text=True, timeout=10, cwd=str(ROOT), check=False)
        assert proc.returncode == 1
        assert "hint" in proc.stderr
    finally:
        blocker.close()


def test_startup_timeout_initialize_within_10_seconds(shards):
    start = time.monotonic()
    proc = run_stdio([json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                  "params": {}})], shards)
    assert time.monotonic() - start < 10.0
    assert json.loads(proc.stdout.splitlines()[0])["result"]["serverInfo"]


def test_nothing_on_stdout_before_initialize(shards):
    # only the reply lines may appear on stdout, never a banner or log line
    proc = run_stdio([json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                  "params": {}})], shards)
    first = json.loads(proc.stdout.splitlines()[0])
    assert first.get("id") == 1  # the first stdout line is already the reply


def test_malformed_json_minus_32700_id_null(shards):
    proc = run_stdio(["not json {{{"], shards)
    reply = json.loads(proc.stdout.splitlines()[0])
    assert reply["error"]["code"] == -32700
    assert reply["id"] is None


def test_valid_non_request_minus_32600_id_null(shards):
    proc = run_stdio(["[1, 2]"], shards)
    reply = json.loads(proc.stdout.splitlines()[0])
    assert reply["error"]["code"] == -32600
    assert reply["id"] is None


def test_oversized_frame_stdio(shards):
    big = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                      "params": {"pad": "x" * 70000}})
    proc = run_stdio([big], shards)
    reply = json.loads(proc.stdout.splitlines()[0])
    assert reply["error"]["data"]["reason"] == "request_too_large"


def test_oversized_response_budget_applies_before_the_frame(shards):
    # a tools/call response on the wire never exceeds the 16384-byte success
    # budget (9.5); the bound is applied inside the envelope layer before
    # the frame is written
    call = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": "reposhard_orient",
                                  "arguments": {"query": "alpha", "k": 20}}})
    proc = run_stdio([call], shards)
    line = proc.stdout.splitlines()[0]
    envelope_text = json.loads(line)["result"]["content"][0]["text"]
    assert len(envelope_text.encode()) <= 16384


def test_version_identity_present(shards):
    proc = run_stdio([json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                  "params": {}})], shards)
    info = json.loads(proc.stdout.splitlines()[0])["result"]["serverInfo"]
    assert info["relateDb"] == "1.6.0"
    assert info["version"]


def test_version_mismatch_fails_at_start(monkeypatch):
    import importlib.metadata as md

    from reposhard.mcp.startup import StartFailure, check_versions
    monkeypatch.setattr(md, "version", lambda dist: "0.0.0")
    with pytest.raises(StartFailure):
        check_versions()


def test_slow_call_returns_query_timeout(shards):
    from reposhard.mcp.adapter import Adapter
    adapter = Adapter(shards)
    try:
        envelope = adapter.run_tool_with_budget(
            "reposhard_orient", {"query": "alpha", "k": 5}, budget_ms=0)
        assert envelope["error"]["code"] == "query_timeout"
    finally:
        adapter.close()


def test_repeated_calls_return_identical_envelopes(shards):
    # the excessive-calls row: the MVP applies no call-rate limit; each call
    # is bounded by the caps and repeated calls return identical envelopes
    from reposhard.mcp.adapter import Adapter
    adapter = Adapter(shards)
    try:
        call = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "reposhard_orient",
                                      "arguments": {"query": "alpha", "k": 5}}})
        first = adapter.call_stdio_line(call)
        for _ in range(10):
            assert adapter.call_stdio_line(call) == first
    finally:
        adapter.close()
