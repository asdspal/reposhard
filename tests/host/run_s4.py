#!/usr/bin/env python3
"""S-4 host run (M4.10): call all three tools over each transport 30 times
per tool; print p50 and p95 per tool and transport; exit 1 unless every
tool succeeds on both transports.

Usage: python tests/host/run_s4.py --transport stdio|http [--shards DIR]

With no --shards, a tiny fixture is indexed once into a temp directory.
"""
import argparse
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from host.mcp_host import HttpHost, StdioHost, handshake

CALLS_PER_TOOL = 30


def build_fixture(tmp):
    src = Path(tmp) / "src"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "mod.py").write_text(
        '"""Mod."""\n\n\ndef alpha(x):\n    return x\n\n\ndef beta():\n    return alpha(1)\n')
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    for cmd in (["git", "init", "-q", str(src)], ["git", "-C", str(src), "add", "-A"],
                ["git", "-C", str(src), "commit", "-qm", "init"]):
        subprocess.run(cmd, check=True, env=env, capture_output=True)
    out = Path(tmp) / "out"
    subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, check=True)
    return str(out)


def tool_calls(host, orient_args, blast_args, hidden_args):
    calls = {}
    for name, args in (
        ("reposhard_orient", orient_args),
        ("reposhard_blast_radius", blast_args),
        ("reposhard_hidden_coupling", hidden_args),
    ):
        latencies = []
        for _ in range(CALLS_PER_TOOL):
            start = time.monotonic()
            reply = host.call("tools/call", {"name": name, "arguments": args})
            elapsed_ms = (time.monotonic() - start) * 1000.0
            result = reply.get("result", {})
            envelope = result.get("structuredContent", {})
            if not envelope.get("ok"):
                return None, f"{name} failed: {envelope.get('error', {})}"
            latencies.append(elapsed_ms)
        latencies.sort()
        calls[name] = {
            "p50": round(statistics.median(latencies), 3),
            "p95": round(latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))], 3),
            "min": round(latencies[0], 3),
            "max": round(latencies[-1], 3),
        }
    return calls, None


def run(transport, shards_dir):
    server = None
    if transport == "stdio":
        host = StdioHost(shards_dir)
    else:
        import socket
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        server = subprocess.Popen(
            [sys.executable, "-m", "reposhard", "serve", "http",
             "--out", shards_dir, "--port", str(port)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        url = f"http://127.0.0.1:{port}"
        host = HttpHost(url)
        # wait for the listener before the handshake
        import urllib.error
        import urllib.request
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                req = urllib.request.Request(
                    url + "/mcp", method="GET")
                urllib.request.urlopen(req, timeout=1)
                break
            except urllib.error.HTTPError:
                break  # any HTTP response means the listener is up
            except OSError:
                time.sleep(0.1)
    try:
        info = handshake(host)
        print(f"serverInfo: {info}")
        # pick a real symbol id for the blast calls
        orient = host.call("tools/call", {"name": "reposhard_orient",
                                          "arguments": {"query": "alpha", "k": 5}})
        rows = orient["result"]["structuredContent"]["rows"]
        api = next(r for r in rows if r["row_kind"] == "PublicAPI")
        calls, failure = tool_calls(
            host,
            {"query": "alpha", "k": 5},
            {"symbol_id": api["row_id"], "depth": 1},
            {"file_path": "pkg/mod.py", "min_weight": 0.0})
        if failure:
            print(f"S-4 FAIL ({transport}): {failure}")
            return 1
        print(f"transport: {transport}")
        for name, stats in sorted(calls.items()):
            print(f"  {name}: p50 {stats['p50']} ms, p95 {stats['p95']} ms"
                  f" (min {stats['min']}, max {stats['max']}, n={CALLS_PER_TOOL})")
        print(f"S-4 PASS ({transport})")
        return 0
    finally:
        host.close()
        if server is not None:
            server.kill()
            server.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--transport", choices=["stdio", "http"], required=True)
    parser.add_argument("--shards", default=None)
    args = parser.parse_args()
    if args.shards:
        return run(args.transport, args.shards)
    with tempfile.TemporaryDirectory() as tmp:
        return run(args.transport, build_fixture(tmp))


if __name__ == "__main__":
    sys.exit(main())


# ------------------------------------------------------------- pytest cases


def test_s4_stdio():
    with tempfile.TemporaryDirectory() as tmp:
        assert run("stdio", build_fixture(tmp)) == 0


def test_s4_http():
    with tempfile.TemporaryDirectory() as tmp:
        assert run("http", build_fixture(tmp)) == 0
