"""M5.8/R-014: record the demo video programmatically.

Every command shown runs FOR REAL during recording: the indexing of the
sample fixture runs the actual indexer, and the tool calls go through the
actual MCP server over stdio with the scripted host of tests/host. Only the
terminal rendering is synthetic: the captured text timeline is drawn into
frames with Pillow and encoded with ffmpeg. The video is a real demo of the
real software, not a mockup.
"""
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------- step 1: capture real output -------------------------------

def capture():
    """Run the real demo steps and capture a script of (kind, text) segments."""
    segments = []
    work = subprocess.run(["mktemp", "-d"], capture_output=True, text=True, check=True).stdout.strip()

    # 1. build a tiny real repository to index
    subprocess.run(["git", "init", "-q", work + "/shop"], check=True)
    os.makedirs(work + "/shop/cart", exist_ok=True)
    with open(work + "/shop/cart/core.py", "w") as fh:
        fh.write('"""Shopping cart core."""\n\n\ndef total(items):\n    return sum(i.price for i in items)\n\n\ndef checkout(cart):\n    return total(cart.items)\n')
    with open(work + "/shop/cart/api.py", "w") as fh:
        fh.write('"""Cart API."""\n\nfrom .core import checkout, total\n\n\ndef price(cart):\n    return total(cart.items)\n\n\ndef pay(cart):\n    return checkout(cart)\n')
    with open(work + "/shop/test_cart.py", "w") as fh:
        fh.write('from cart.core import total\n\n\ndef test_total():\n    assert total([]) == 0\n')
    env = dict(os.environ, GIT_AUTHOR_NAME="demo", GIT_AUTHOR_EMAIL="d@d",
               GIT_COMMITTER_NAME="demo", GIT_COMMITTER_EMAIL="d@d")
    subprocess.run(["git", "-C", work + "/shop", "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", work + "/shop", "commit", "-qm", "initial cart"], check=True, env=env)
    for i in range(3):
        with open(work + "/shop/cart/core.py", "a") as fh:
            fh.write("\n# tweak %d\n" % i)
        with open(work + "/shop/cart/api.py", "a") as fh:
            fh.write("\n# tweak %d\n" % i)
        subprocess.run(["git", "-C", work + "/shop", "add", "-A"], check=True, env=env)
        subprocess.run(["git", "-C", work + "/shop", "commit", "-qm", "tune %d" % i], check=True, env=env)

    segments.append(("cmd", "python -m reposhard index ./shop --out shards"))
    proc = subprocess.run(
        [os.path.join(ROOT, ".venv/bin/python"), "-m", "reposhard", "index", work + "/shop", "--out", work + "/shards"],
        capture_output=True, text=True, cwd=work)
    segments.append(("out", proc.stdout.strip()))
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)

    # 2. two tool calls through the MCP stdio server (real server process)
    sys.path.insert(0, os.path.join(ROOT, "tests", "host"))
    import mcp_host

    segments.append(("cmd", "python -m reposhard serve stdio --out shards   # MCP host connected"))
    server = mcp_host.StdioHost(work + "/shards")
    server.call("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                               "clientInfo": {"name": "demo", "version": "0"}})
    server.notify("notifications/initialized")

    def tool(name, arguments):
        reply = server.call("tools/call", {"name": name, "arguments": arguments})
        content = reply.get("result", {}).get("structuredContent")
        return content if content is not None else reply

    try:
        q1 = tool("reposhard_orient", {"query": "checkout total", "k": 5})
        segments.append(("cmd", 'host> reposhard_orient(query="checkout total", k=5)'))
        segments.append(("out", json.dumps(q1, indent=None)[:900]))

        # find a real symbol id from the orient rows for blast radius
        rows = q1.get("rows", [])
        sid = rows[0]["row_id"] if rows else "py:cart/core.py:total:function:00000000"
        segments.append(("cmd", 'host> reposhard_blast_radius(symbol_id="%s", depth=2)' % sid))
        q2 = tool("reposhard_blast_radius", {"symbol_id": sid, "depth": 2})
        segments.append(("out", json.dumps(q2, indent=None)[:900]))

        segments.append(("cmd", 'host> reposhard_hidden_coupling(file_path="cart/core.py")'))
        q3 = tool("reposhard_hidden_coupling", {"file_path": "cart/core.py"})
        segments.append(("out", json.dumps(q3, indent=None)[:600]))
    finally:
        server.close()
    return segments


def main():
    segments = capture()
    with open(os.path.join(ROOT, "demo", "capture.json"), "w") as fh:
        json.dump(segments, fh)
    print("captured", len(segments), "segments")


if __name__ == "__main__":
    main()
