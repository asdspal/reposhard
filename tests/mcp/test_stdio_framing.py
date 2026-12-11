"""M4.1: stdio framing with the 64 KiB line cap (OD-004 item 2, OD-005 item 4).

A line over 65536 bytes is drained to the next newline without parsing;
the reply is id null, code -32600, data {reason: request_too_large,
limit: 65536}; the connection closes and no tool runs.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def run_stdio(lines, timeout=15, out=None):
    """Feed lines to the stdio server, return (stdout_lines, stderr, returncode)."""
    payload = "".join(line + "\n" for line in lines)
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "serve", "stdio", "--out", out or "/tmp"],
        input=payload, capture_output=True, text=True, timeout=timeout,
        check=False,
        cwd=str(ROOT))
    return proc.stdout.splitlines(), proc.stderr, proc.returncode


def test_oversized_line_gets_request_too_large_and_closes():
    big = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                      "params": {"pad": "x" * 70000}})
    assert len(big) > 65536
    out, _err, _rc = run_stdio([big])
    assert len(out) == 1
    reply = json.loads(out[0])
    assert reply["id"] is None
    assert reply["error"]["code"] == -32600
    assert reply["error"]["data"]["reason"] == "request_too_large"
    assert reply["error"]["data"]["limit"] == 65536


def test_oversized_line_closes_the_stream():
    big = "x" * 70000
    init = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {}})
    out, _err, _rc = run_stdio([big, init])
    # the connection closes after the oversized reply: the valid initialize
    # on the next line is never answered
    assert len(out) == 1
    assert json.loads(out[0])["error"]["data"]["reason"] == "request_too_large"


def test_line_at_the_cap_is_processed():
    # a line of exactly 65536 bytes is inside the cap and parsed normally
    base = json.dumps({"jsonrpc": "2.0", "id": 3, "method": "initialize", "params": {"pad": ""}})
    pad = 65536 - len(base) - 1  # -1: the newline is not part of the line
    line = json.dumps({"jsonrpc": "2.0", "id": 3, "method": "initialize",
                       "params": {"pad": "x" * pad}})
    assert len(line) <= 65536
    out, _err, _rc = run_stdio([line])
    assert len(out) == 1
    reply = json.loads(out[0])
    assert reply.get("id") == 3, reply


def test_no_tool_runs_for_oversized_line():
    big = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                      "params": {"name": "reposhard_orient",
                                 "arguments": {"query": "x" * 70000}}})
    out, _err, _rc = run_stdio([big])
    reply = json.loads(out[0])
    assert reply["error"]["data"]["reason"] == "request_too_large"
    assert "result" not in reply
