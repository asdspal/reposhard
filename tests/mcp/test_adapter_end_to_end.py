"""M4.8: the adapter serves both transports off the three shards (OD-005
item 3, OD-012 item 3). Envelopes match across transports; a post-start
in-place edit yields shard_tampered with zero queries run."""
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

from reposhard.mcp.adapter import Adapter

ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture(scope="module")
def fixture(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("adapter")
    src = tmp / "src"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "mod.py").write_text(
        '"""Mod."""\n\n\ndef alpha(x):\n    return x\n\n\ndef beta():\n    return alpha(1)\n')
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


def rpc(method, rid=1, params=None):
    msg = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params is not None:
        msg["params"] = params
    return json.dumps(msg)


def call_http(url, name, arguments):
    body = rpc("tools/call", params={"name": name, "arguments": arguments})
    req = urllib.request.Request(url + "/mcp", data=body.encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())["result"]["structuredContent"]


@pytest.fixture()
def adapter(fixture):
    ad = Adapter(fixture)
    yield ad
    ad.close()


def stdio_call(adapter, name, arguments):
    return adapter.call_stdio_line(
        rpc("tools/call", params={"name": name, "arguments": arguments}))


def test_envelopes_match_across_transports(adapter):
    _thread, url = adapter.serve_http_background(0)
    try:
        for name, args in (
            ("reposhard_orient", {"query": "alpha", "k": 5}),
            ("reposhard_hidden_coupling", {"file_path": "pkg/mod.py", "min_weight": 0.0}),
        ):
            over_stdio = stdio_call(adapter, name, args)
            over_http = call_http(url, name, args)
            assert over_stdio == over_http, name
            assert over_stdio["ok"] is True, over_stdio
        # blast needs a real symbol id from the orient rows
        orient = stdio_call(adapter, "reposhard_orient", {"query": "alpha", "k": 5})
        api = next(r for r in orient["rows"] if r["row_kind"] == "PublicAPI")
        args = {"symbol_id": api["row_id"], "depth": 1}
        assert stdio_call(adapter, "reposhard_blast_radius", args) == \
            call_http(url, "reposhard_blast_radius", args)
    finally:
        adapter.stop_http()


def test_post_start_shard_edit_is_tampered_with_zero_queries(adapter, fixture):
    from reposhard.readpath import QUERY_COUNTER
    before = QUERY_COUNTER[0]
    generation = (Path(fixture) / "current").read_text().strip()
    shard = Path(fixture) / "generations" / generation / "evolution.rl"
    size = shard.stat().st_size
    with open(shard, "ab") as fh:
        fh.write(b"x")
    try:
        envelope = stdio_call(adapter, "reposhard_hidden_coupling",
                              {"file_path": "pkg/mod.py", "min_weight": 0.0})
        assert envelope["ok"] is False
        assert envelope["error"]["code"] == "shard_tampered"
        assert QUERY_COUNTER[0] == before  # zero queries ran
    finally:
        # restore the byte-exact shard so the module fixture stays usable
        with open(shard, "r+b") as fh:
            fh.truncate(size)


def test_slow_call_returns_query_timeout_and_recovers(adapter):
    # the adapter runs every call through the budget; a call that cannot
    # finish inside it returns query_timeout and the next call succeeds
    envelope = adapter.run_tool_with_budget(
        "reposhard_orient", {"query": "alpha", "k": 5}, budget_ms=0)
    assert envelope["error"]["code"] == "query_timeout"
    ok = stdio_call(adapter, "reposhard_orient", {"query": "alpha", "k": 5})
    assert ok["ok"] is True
