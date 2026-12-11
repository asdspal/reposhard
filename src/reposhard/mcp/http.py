"""Streamable HTTP transport on POST /mcp (blueprint 14.3; A-013 for the
status codes the MCP specification does not pin).

One endpoint, no session, no Mcp-Session-Id. The listener binds 127.0.0.1
only; Host and Origin must be loopback and are the only access control. No
credential is stored and a supplied Authorization header has no effect.
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from reposhard.mcp.dispatcher import dispatch
from reposhard.mcp.guard import check as guard_check
from reposhard.mcp.stdio import LINE_LIMIT, oversized_reply


class McpHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # silence the default stderr access log noise
        pass

    def _send(self, status, body=b"", content_type="application/json", extra=None):
        self.send_response(status)
        if content_type and body:
            self.send_header("Content-Type", content_type)
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _access_allowed(self):
        return guard_check(self.headers.get("Host", ""),
                           self.headers.get("Origin", ""), self.headers)

    def do_GET(self):
        if not self._access_allowed():
            self._send(403, b"")
            return
        if self.path != "/mcp":
            self._send(404, b"")
            return
        self._send(405, b"", extra={"Allow": "POST"})

    def do_POST(self):
        if not self._access_allowed():
            self._send(403, b"")
            return
        if self.path != "/mcp":
            self._send(404, b"")
            return
        content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip()
        if content_type != "application/json":
            self._send(415, b"")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > LINE_LIMIT:
            self._drain(length)
            body = json.dumps(oversized_reply(), separators=(",", ":")).encode()
            self._send(413, body)
            return
        raw = self.rfile.read(length) if length else b""
        if len(raw) > LINE_LIMIT:
            self._send(413, json.dumps(oversized_reply(), separators=(",", ":")).encode())
            return
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            reply = json.dumps({"jsonrpc": "2.0", "id": None,
                                "error": {"code": -32700, "message": "Parse error"}},
                               separators=(",", ":")).encode()
            self._send(400, reply)
            return
        # parse-level errors are HTTP 400; everything else is 200 (A-013)
        status = 200
        parse_probe = None
        try:
            import json as _json
            parse_probe = _json.loads(text) if text.strip() else None
        except ValueError:
            pass
        reply = dispatch(text)
        if reply is None:
            self._send(202, b"")
            return
        if reply.get("error", {}).get("code") in (-32700, -32600) or parse_probe is None and reply.get("error"):
            status = 400
        self._send(status, json.dumps(reply, separators=(",", ":")).encode())

    def _drain(self, length):
        remaining = length
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 8192))
            if not chunk:
                return
            remaining -= len(chunk)


def make_server(host, port):
    """The listener binds 127.0.0.1 only, never a wildcard address."""
    if host != "127.0.0.1":
        raise ValueError("the MCP listener binds 127.0.0.1 only (14.3)")
    return ThreadingHTTPServer((host, port), McpHandler)
