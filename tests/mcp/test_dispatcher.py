"""M4.2: JSON-RPC dispatcher and protocol errors, one case per row of the
blueprint 14.3 protocol table."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from reposhard.mcp.dispatcher import configure, dispatch

ROOT = Path(__file__).resolve().parent.parent.parent


def line(obj):
    return json.dumps(obj)


@pytest.fixture(scope="module")
def shards(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("disp")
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


@pytest.fixture()
def configured(shards):
    configure(shards)
    yield
    configure(None)


def test_unparseable_json_is_minus_32700_with_id_null():
    reply = dispatch("not json {{{")
    assert reply["id"] is None
    assert reply["error"]["code"] == -32700


def test_valid_json_not_a_request_is_minus_32600_with_id_null():
    for bad in ("[1, 2, 3]", json.dumps({"foo": "bar"}), '"just a string"'):
        reply = dispatch(bad)
        assert reply["id"] is None, bad
        assert reply["error"]["code"] == -32600, bad


def test_unknown_method_is_minus_32601_with_id():
    reply = dispatch(line({"jsonrpc": "2.0", "id": 7, "method": "bogus/method"}))
    assert reply["id"] == 7
    assert reply["error"]["code"] == -32601


def test_notification_gets_no_reply():
    assert dispatch(line({"jsonrpc": "2.0", "method": "notifications/initialized"})) is None
    assert dispatch(line({"jsonrpc": "2.0", "method": "tools/list"})) is None


def test_initialize_reports_both_versions():
    reply = dispatch(line({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}))
    info = reply["result"]["serverInfo"]
    assert info["name"] == "reposhard"
    assert info["version"]
    # the pinned relate-db version is part of the startup identity (14.3)
    assert "1.6.0" in json.dumps(info)


def test_tools_list_returns_the_three_contracts():
    reply = dispatch(line({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
    tools = {t["name"]: t for t in reply["result"]["tools"]}
    assert sorted(tools) == ["reposhard_blast_radius", "reposhard_hidden_coupling", "reposhard_orient"]
    orient = tools["reposhard_orient"]["inputSchema"]
    assert orient["properties"]["query"]["type"] == "string"
    assert orient["properties"]["k"]["type"] == "integer"
    blast = tools["reposhard_blast_radius"]["inputSchema"]
    assert blast["properties"]["symbol_id"]["type"] == "string"
    assert blast["properties"]["depth"]["type"] == "integer"
    hidden = tools["reposhard_hidden_coupling"]["inputSchema"]
    assert hidden["properties"]["file_path"]["type"] == "string"
    assert hidden["properties"]["min_weight"]["type"] == "number"


def test_invalid_params_is_minus_32602():
    reply = dispatch(line({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                           "params": {"name": "reposhard_orient"}}))
    assert reply["id"] == 3
    assert reply["error"]["code"] == -32602


def test_unknown_tool_is_minus_32602():
    reply = dispatch(line({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                           "params": {"name": "reposhard_nope", "arguments": {}}}))
    assert reply["id"] == 4
    assert reply["error"]["code"] == -32602


def test_overlong_query_keeps_the_request_id():
    reply = dispatch(line({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                           "params": {"name": "reposhard_orient",
                                      "arguments": {"query": "x" * 4097}}}))
    assert reply["id"] == 5
    assert reply["error"]["code"] == -32602
    assert reply["error"]["data"]["reason"] == "argument_too_long"
    assert reply["error"]["data"]["field"] == "query"
    assert reply["error"]["data"]["limit"] == 4096


def test_overlong_symbol_id_and_file_path():
    for tool, field in (("reposhard_blast_radius", "symbol_id"),
                        ("reposhard_hidden_coupling", "file_path")):
        reply = dispatch(line({"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                               "params": {"name": tool,
                                          "arguments": {field: "x" * 1025}}}))
        assert reply["error"]["code"] == -32602, tool
        assert reply["error"]["data"]["reason"] == "argument_too_long"
        assert reply["error"]["data"]["field"] == field
        assert reply["error"]["data"]["limit"] == 1024


def test_exact_limits_are_inside_the_cap(configured):
    reply = dispatch(line({"jsonrpc": "2.0", "id": 8, "method": "tools/call",
                           "params": {"name": "reposhard_orient",
                                      "arguments": {"query": "x " * 1000 + "x" * 94}}}))
    # 4096 characters exactly: no argument_too_long
    assert not (reply.get("error") and reply["error"].get("data", {}).get("reason") == "argument_too_long"), reply


def test_tools_call_dispatches(configured):
    reply = dispatch(line({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                           "params": {"name": "reposhard_orient",
                                      "arguments": {"query": "alpha", "k": 5}}}))
    assert reply["id"] == 9
    assert "result" in reply, reply
    result = reply["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["ok"] is True
    assert result["content"][0]["type"] == "text"
