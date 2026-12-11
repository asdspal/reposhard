"""Scripted MCP client for the S-4 host run (M4.10).

Speaks initialize, notifications/initialized, tools/list and tools/call
over subprocess stdio and over POST /mcp. Python 3.9 syntax.
"""
import json
import subprocess
import sys
import urllib.request


class StdioHost:
    def __init__(self, shards_dir):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "reposhard", "serve", "stdio", "--out", shards_dir],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self._next_id = 0

    def call(self, method, params=None):
        self._next_id += 1
        msg = {"jsonrpc": "2.0", "id": self._next_id, "method": method}
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        return json.loads(line)

    def notify(self, method):
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.proc.stdin.flush()

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        self.proc.wait(timeout=5)


class HttpHost:
    def __init__(self, url):
        self.url = url
        self._next_id = 0

    def call(self, method, params=None):
        self._next_id += 1
        msg = {"jsonrpc": "2.0", "id": self._next_id, "method": method}
        if params is not None:
            msg["params"] = params
        req = urllib.request.Request(
            self.url + "/mcp", data=json.dumps(msg).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())

    def notify(self, method):
        msg = {"jsonrpc": "2.0", "method": method}
        req = urllib.request.Request(
            self.url + "/mcp", data=json.dumps(msg).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5):
                pass
        except urllib.error.HTTPError as exc:
            if exc.code != 202:
                raise

    def close(self):
        pass


def handshake(host):
    init = host.call("initialize", {})
    assert "serverInfo" in init.get("result", {}), init
    host.notify("notifications/initialized")
    listing = host.call("tools/list")
    names = sorted(t["name"] for t in listing["result"]["tools"])
    assert names == ["reposhard_blast_radius", "reposhard_hidden_coupling", "reposhard_orient"], names
    return init["result"]["serverInfo"]
