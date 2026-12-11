"""M4.4: streamable HTTP contract on POST /mcp (blueprint 14.3, A-013)."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from reposhard.mcp.http import make_server


@pytest.fixture(scope="module")
def server():
    srv = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    thread.join()


def post(base, body, path="/mcp", content_type="application/json", headers=None):
    data = body.encode() if isinstance(body, str) else body
    req = urllib.request.Request(
        base + path, data=data, method="POST",
        headers={"Content-Type": content_type, **(headers or {})})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, dict(resp.headers), resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read().decode()


def get(base, path="/mcp"):
    req = urllib.request.Request(base + path, method="GET")
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, dict(resp.headers), resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read().decode()


def rpc(method, rid=1, params=None):
    msg = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params is not None:
        msg["params"] = params
    return json.dumps(msg)


def test_notification_returns_202_with_no_body(server):
    status, _headers, body = post(server, json.dumps(
        {"jsonrpc": "2.0", "method": "notifications/initialized"}))
    assert status == 202
    assert body == ""


def test_get_returns_405_with_allow_post(server):
    status, headers, _body = get(server)
    assert status == 405
    assert headers.get("Allow") == "POST"


def test_other_path_returns_404(server):
    status, _headers, _body = post(server, rpc("initialize"), path="/other")
    assert status == 404


def test_wrong_content_type_returns_415(server):
    status, _headers, _body = post(server, rpc("initialize"), content_type="text/plain")
    assert status == 415


def test_unparseable_json_returns_400_with_minus_32700(server):
    status, _headers, body = post(server, "not json {{{")
    assert status == 400
    assert json.loads(body)["error"]["code"] == -32700


def test_non_request_returns_400_with_minus_32600(server):
    status, _headers, body = post(server, "[1, 2, 3]")
    assert status == 400
    assert json.loads(body)["error"]["code"] == -32600


def test_unknown_method_is_200_with_minus_32601(server):
    status, _headers, body = post(server, rpc("bogus/method"))
    assert status == 200
    reply = json.loads(body)
    assert reply["error"]["code"] == -32601
    assert reply["id"] == 1


def test_invalid_params_is_200_with_minus_32602(server):
    status, _headers, body = post(server, rpc("tools/call", params={"name": "reposhard_orient"}))
    assert status == 200
    assert json.loads(body)["error"]["code"] == -32602


def test_body_over_65536_returns_413(server):
    big = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                      "params": {"pad": "x" * 70000}})
    status, _headers, body = post(server, big)
    assert status == 413
    reply = json.loads(body)
    assert reply["error"]["code"] == -32600
    assert reply["error"]["data"]["reason"] == "request_too_large"
    assert reply["error"]["data"]["limit"] == 65536


def test_valid_initialize_round_trip(server):
    status, headers, body = post(server, rpc("initialize", params={}))
    assert status == 200
    assert "application/json" in headers.get("Content-Type", "")
    reply = json.loads(body)
    assert reply["result"]["serverInfo"]["name"] == "reposhard"
    assert "Mcp-Session-Id" not in headers


def test_non_loopback_host_is_refused(server):
    status, _headers, _body = post(server, rpc("initialize"), headers={"Host": "evil.example.com"})
    assert status == 403


def test_non_loopback_origin_is_refused(server):
    status, _headers, _body = post(server, rpc("initialize"),
                                   headers={"Origin": "https://evil.example.com"})
    assert status == 403


def test_loopback_origin_is_accepted(server):
    status, _headers, _body = post(server, rpc("initialize"),
                                   headers={"Origin": "http://localhost:8765"})
    assert status == 200


def test_authorization_header_has_no_effect(server):
    # no credential is stored; a supplied Authorization header neither helps
    # nor hurts access (OD-005 item 6)
    status, _headers, _body = post(server, rpc("initialize"),
                                   headers={"Authorization": "Bearer wrong"})
    assert status == 200


def test_server_binds_loopback_only():
    srv = make_server("127.0.0.1", 0)
    assert srv.server_address[0] == "127.0.0.1"
    srv.server_close()
