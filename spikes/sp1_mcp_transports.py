#!/usr/bin/env python3
"""Spike SP-1: scripted MCP host over stdio and streamable HTTP.

One stub server speaks MCP on stdio and on POST /mcp at 127.0.0.1 with fixed
tools/list and tools/call answers. A scripted host runs initialize,
notifications/initialized, tools/list, tools/call, and the 202, 405, 415 and
413 checks, and records latency for 30 calls per transport.

Framing rules from blueprint 14.3:
- stdio: UTF-8, one JSON-RPC message per line; the reader keeps a 65536-byte
  buffer cap and drains an oversized line; unparseable JSON returns -32700 with
  id null; valid JSON that is not a JSON-RPC request returns -32600 with id
  null; nothing but MCP messages on stdout.
- HTTP: one endpoint POST /mcp, Content-Type application/json; a notification
  returns 202 with no body; GET returns 405 with Allow: POST; another path
  returns 404; a wrong Content-Type returns 415; unparseable JSON returns 400
  with -32700; a non-request body returns 400 with -32600; an unknown method
  returns -32601 as a 200 JSON-RPC error; a body above 65536 bytes returns 413.

Usage: sp1_mcp_transports.py --transport stdio|http|both
       sp1_mcp_transports.py --serve-stdio   (server mode, used by the host)

Python 3.9 syntax (A-101).
"""

import json
import sys
import threading
import time

sys.dont_write_bytecode = True

FRAME_CAP = 65536
SAMPLES = 30
PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "reposhard-spike-stub", "version": "0.1.0"}
TOOLS = [
    {"name": "reposhard_orient", "description": "stub", "inputSchema": {"type": "object"}},
    {"name": "reposhard_blast_radius", "description": "stub", "inputSchema": {"type": "object"}},
    {"name": "reposhard_hidden_coupling", "description": "stub", "inputSchema": {"type": "object"}},
]
TOOL_RESULT = {
    "content": [{"type": "text", "text": "{\"rows\": [], \"count\": 0, \"stub\": true}"}],
    "isError": False,
}


def error_frame(frame_id, code, message, data=None):
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": frame_id, "error": err}


def result_frame(frame_id, result):
    return {"jsonrpc": "2.0", "id": frame_id, "result": result}


def is_request(msg):
    return (
        isinstance(msg, dict)
        and msg.get("jsonrpc") == "2.0"
        and isinstance(msg.get("method"), str)
    )


def is_notification(msg):
    return is_request(msg) and "id" not in msg


def dispatch(msg):
    """Shared dispatcher for both transports.

    Returns (response_dict_or_None, close_after). None means no response
    (a notification). Notifications of tools/call never happen in practice.
    """
    method = msg["method"]
    frame_id = msg.get("id")
    if is_notification(msg):
        return None, False
    if method == "initialize":
        return result_frame(frame_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "serverInfo": SERVER_INFO,
            "capabilities": {"tools": {}},
        }), False
    if method == "tools/list":
        return result_frame(frame_id, {"tools": TOOLS}), False
    if method == "tools/call":
        return result_frame(frame_id, TOOL_RESULT), False
    return error_frame(frame_id, -32601, "Method not found"), False


def handle_line(line):
    """Parse and dispatch one stdio line. Returns (response_or_None, close_after)."""
    try:
        msg = json.loads(line)
    except ValueError:
        return error_frame(None, -32700, "Parse error"), False
    if not is_request(msg):
        return error_frame(None, -32600, "Invalid Request"), False
    return dispatch(msg)


# ---------------------------------------------------------------- stdio server


def serve_stdio():
    """Server mode: read newline-delimited JSON-RPC from stdin, write to stdout.

    Only JSON-RPC lines go to stdout; anything else breaks the host.
    """
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return 0
        if len(line) > FRAME_CAP:
            # drain to the next newline without parsing
            while line and not line.endswith(b"\n"):
                line = sys.stdin.buffer.readline()
                if len(line) <= FRAME_CAP and line.endswith(b"\n"):
                    break
                if not line:
                    break
            response = error_frame(None, -32600, "Invalid Request",
                                   {"reason": "request_too_large", "limit": FRAME_CAP})
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()
            return 0  # the connection then closes
        try:
            text = line.decode("utf-8")
        except UnicodeDecodeError:
            response = error_frame(None, -32700, "Parse error")
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()
            continue
        response, close_after = handle_line(text.strip())
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()
        if close_after:
            return 0


# ---------------------------------------------------------------- http server


def make_http_server(port):
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # logs go to stderr only
            sys.stderr.write("http: " + fmt % args + "\n")

        def _send_json(self, status, obj):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_empty(self, status, extra=None):
            self.send_response(status)
            if extra:
                for key, value in extra.items():
                    self.send_header(key, value)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _loopback_ok(self):
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin", "")
            for value in (host, origin):
                if not value:
                    continue
                base = value.split(":", 1)[0].strip()
                if base not in ("127.0.0.1", "localhost", "[::1]"):
                    return False
            return True

        def do_GET(self):
            if self.path == "/mcp":
                self._send_empty(405, {"Allow": "POST"})
            else:
                self._send_empty(404)

        def do_POST(self):
            if self.path != "/mcp":
                length = int(self.headers.get("Content-Length", "0") or 0)
                if length:
                    self.rfile.read(length)
                self._send_empty(404)
                return
            if not self._loopback_ok():
                self._send_empty(403)
                return
            ctype = self.headers.get("Content-Type", "")
            if not ctype.startswith("application/json"):
                self._send_empty(415)
                return
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length > FRAME_CAP:
                self.rfile.read(length)
                self._send_json(413, error_frame(None, -32600, "Invalid Request",
                                                 {"reason": "request_too_large", "limit": FRAME_CAP}))
                return
            body = self.rfile.read(length)
            try:
                msg = json.loads(body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send_json(400, error_frame(None, -32700, "Parse error"))
                return
            if not is_request(msg):
                self._send_json(400, error_frame(None, -32600, "Invalid Request"))
                return
            if is_notification(msg):
                dispatch(msg)
                self._send_empty(202)
                return
            response, _ = dispatch(msg)
            self._send_json(200, response)

    server = HTTPServer(("127.0.0.1", port), Handler)
    return server


# ---------------------------------------------------------------- scripted host


def read_frame(stream):
    line = stream.readline()
    if not line:
        raise RuntimeError("server closed stdout unexpectedly")
    return json.loads(line.decode("utf-8"))


def send_frame(stream, obj):
    stream.write(json.dumps(obj).encode("utf-8") + b"\n")
    stream.flush()


class StdioHost:
    def __init__(self):
        import subprocess
        self.proc = subprocess.Popen(
            [sys.executable, __file__, "--serve-stdio"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )

    def call(self, obj):
        send_frame(self.proc.stdin, obj)
        return read_frame(self.proc.stdout)

    def notify(self, obj):
        send_frame(self.proc.stdin, obj)

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


class HttpHost:
    def __init__(self, server, port):
        self.server = server
        self.port = port
        self.thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        self.thread.daemon = True
        self.thread.start()

    def raw(self, method, path, body=None, headers=None):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        out = (resp.status, dict(resp.getheaders()), data)
        conn.close()
        return out

    def post_json(self, obj):
        return self.raw("POST", "/mcp", body=json.dumps(obj),
                        headers={"Content-Type": "application/json"})

    def call(self, obj):
        status, headers, data = self.post_json(obj)
        assert status == 200, "expected 200, got {}".format(status)
        return json.loads(data.decode("utf-8"))

    def notify(self, obj):
        status, headers, data = self.post_json(obj)
        assert status == 202, "expected 202, got {}".format(status)
        assert not data, "202 must have no body"

    def close(self):
        self.server.shutdown()
        self.thread.join(timeout=5)


def check_initialize(host):
    resp = host.call({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                      "params": {"protocolVersion": PROTOCOL_VERSION,
                                 "clientInfo": {"name": "spike-host", "version": "0"},
                                 "capabilities": {}}})
    assert "result" in resp, resp
    assert resp["result"]["serverInfo"] == SERVER_INFO
    assert resp["result"]["protocolVersion"] == PROTOCOL_VERSION
    return True


def check_initialized_notification(host):
    host.notify({"jsonrpc": "2.0", "method": "notifications/initialized"})
    return True


def check_tools_list(host):
    resp = host.call({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert [t["name"] for t in resp["result"]["tools"]] == [t["name"] for t in TOOLS]
    return True


def latency_samples(host):
    samples = []
    for i in range(SAMPLES):
        call = {"jsonrpc": "2.0", "id": 100 + i, "method": "tools/call",
                "params": {"name": "reposhard_orient", "arguments": {"query": "parse", "k": 5}}}
        t0 = time.perf_counter()
        resp = host.call(call)
        samples.append((time.perf_counter() - t0) * 1000)
        assert resp["result"]["isError"] is False
    return samples


def check_stdio_framing(host):
    # malformed JSON -> -32700 with id null
    host.proc.stdin.write(b"this is not json\n")
    host.proc.stdin.flush()
    resp = read_frame(host.proc.stdout)
    assert resp["error"]["code"] == -32700 and resp["id"] is None, resp
    # valid JSON that is not a request -> -32600 with id null
    send_frame(host.proc.stdin, {"jsonrpc": "2.0", "id": 5, "result": {}})
    resp = read_frame(host.proc.stdout)
    assert resp["error"]["code"] == -32600 and resp["id"] is None, resp
    # the server keeps running: a valid call still answers
    resp = host.call({"jsonrpc": "2.0", "id": 6, "method": "tools/list"})
    assert "result" in resp
    return True


def run_stdio():
    host = StdioHost()
    checks = []
    try:
        checks.append(("initialize", check_initialize(host)))
        checks.append(("notifications/initialized accepted", check_initialized_notification(host)))
        checks.append(("tools/list fixed answer", check_tools_list(host)))
        samples = latency_samples(host)
        checks.append(("tools/call x{} answers".format(SAMPLES), len(samples) == SAMPLES))
        checks.append(("malformed -32700 and non-request -32600", check_stdio_framing(host)))
    finally:
        host.close()
    return checks, samples


def run_http():
    server = make_http_server(0)
    port = server.server_address[1]
    host = HttpHost(server, port)
    checks = []
    try:
        checks.append(("initialize", check_initialize(host)))
        checks.append(("notification returns 202 no body", check_initialized_notification(host)))
        checks.append(("tools/list fixed answer", check_tools_list(host)))
        samples = latency_samples(host)
        checks.append(("tools/call x{} answers".format(SAMPLES), len(samples) == SAMPLES))
        # 405: GET on /mcp
        status, headers, _ = host.raw("GET", "/mcp")
        checks.append(("GET returns 405 with Allow POST", status == 405 and headers.get("Allow") == "POST"))
        # 404: another path
        status, _, _ = host.raw("POST", "/other", body="{}", headers={"Content-Type": "application/json"})
        checks.append(("other path returns 404", status == 404))
        # 415: wrong content type
        status, _, _ = host.raw("POST", "/mcp", body="{}", headers={"Content-Type": "text/plain"})
        checks.append(("wrong Content-Type returns 415", status == 415))
        # 413: body over the cap
        big = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"x": "y" * FRAME_CAP}})
        status, _, data = host.raw("POST", "/mcp", body=big, headers={"Content-Type": "application/json"})
        too_large = json.loads(data.decode("utf-8"))
        checks.append(("body over 65536 returns 413 with request_too_large",
                       status == 413 and too_large["error"]["data"]["reason"] == "request_too_large"))
        # 400 -32700: unparseable JSON
        status, _, data = host.raw("POST", "/mcp", body="not json", headers={"Content-Type": "application/json"})
        parse_err = json.loads(data.decode("utf-8"))
        checks.append(("unparseable JSON returns 400 with -32700", status == 400 and parse_err["error"]["code"] == -32700))
        # 400 -32600: valid JSON, not a request
        status, _, data = host.raw("POST", "/mcp", body=json.dumps({"jsonrpc": "2.0", "id": 9, "result": {}}),
                                   headers={"Content-Type": "application/json"})
        inv = json.loads(data.decode("utf-8"))
        checks.append(("non-request returns 400 with -32600", status == 400 and inv["error"]["code"] == -32600))
        # -32601 as HTTP 200: unknown method
        status, _, data = host.post_json({"jsonrpc": "2.0", "id": 10, "method": "no/such"})
        unk = json.loads(data.decode("utf-8"))
        checks.append(("unknown method returns -32601 as HTTP 200", status == 200 and unk["error"]["code"] == -32601))
    finally:
        host.close()
    return checks, samples


def main():
    transport = "both"
    if "--transport" in sys.argv:
        transport = sys.argv[sys.argv.index("--transport") + 1]
    names = ["stdio", "http"] if transport == "both" else [transport]
    failures = []
    for name in names:
        if name == "stdio":
            checks, samples = run_stdio()
        else:
            checks, samples = run_http()
        print("== {} ==".format(name))
        for label, ok in checks:
            print("{}: {}".format(label, "PASS" if ok else "FAIL"))
            if not ok:
                failures.append((name, label))
        samples = sorted(samples)
        p50 = samples[len(samples) // 2]
        p95 = samples[max(int(0.95 * len(samples)) - 1, 0)]
        print("latency {}: samples={} p50={:.3f} ms p95={:.3f} ms min={:.3f} ms max={:.3f} ms".format(
            name, len(samples), p50, p95, samples[0], samples[-1]))
    if failures:
        print("SP1_TRANSPORTS=FAIL failures={}".format(failures))
        return 1
    print("SP1_TRANSPORTS=PASS")
    return 0


if __name__ == "__main__":
    if "--serve-stdio" in sys.argv:
        sys.exit(serve_stdio())
    sys.exit(main())
