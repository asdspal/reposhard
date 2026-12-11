#!/usr/bin/env python3
"""README first-result verification: spawn `reposhard serve stdio --out <dir>`,
perform one MCP orient call, and require at least one row.

Usage: python scripts/first_result.py <shards-dir>
"""
import json
import subprocess
import sys


def main(argv):
    if len(argv) != 2:
        print("usage: first_result.py <shards-dir>", file=sys.stderr)
        return 2
    proc = subprocess.Popen(
        [sys.executable, "-m", "reposhard", "serve", "stdio", "--out", argv[1]],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        initialize = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "reposhard_orient", "arguments": {"query": "parse", "k": 2}}}
        proc.stdin.write(json.dumps(initialize) + "\n")
        proc.stdin.write(json.dumps(call) + "\n")
        proc.stdin.flush()
        rows = None
        for _line in range(20):
            line = proc.stdout.readline()
            if not line:
                break
            try:
                reply = json.loads(line)
            except ValueError:
                continue
            if reply.get("id") == 2:
                rows = reply.get("result", {}).get("structuredContent", {}).get("rows", [])
                break
        if not rows:
            print("FAIL: orient on the committed sample shards returned no rows", file=sys.stderr)
            return 1
        print(f"first result: orient parse k=2 rows={len(rows)}")
        return 0
    finally:
        proc.kill()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
