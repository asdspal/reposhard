"""Second demo cut: measured agent evidence first, then the product in action.

Same honesty standard as record_demo.py: every command runs for real during
capture; the benchmark numbers are read out of the committed result files;
only the terminal rendering is synthetic.
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def agent_stats():
    """Read the committed 90-episode results and compute the headline numbers."""
    from pathlib import Path
    from collections import defaultdict
    cells = defaultdict(list)
    for p in sorted(Path(ROOT, "bench", "agentbench", "results-final").glob("*.json")):
        rec = json.loads(p.read_text())
        cells[(rec["task_id"], rec["arm"])].append(rec)
    totals = defaultdict(int)
    hard = {}
    for (task, arm), recs in cells.items():
        hits = sum(r["score"]["hit"] for r in recs)
        totals[arm] += hits
        if task.endswith("13398"):
            hard[arm] = hits
    # inertia count
    grep_calls = orient_calls = 0
    for (task, arm), recs in cells.items():
        if arm != "both":
            continue
        for r in recs:
            for ev in r["transcript"]:
                if ev["role"] == "assistant":
                    for tc in ev["tool_calls"]:
                        if tc["name"] == "grep":
                            grep_calls += 1
                        if tc["name"] == "reposhard_orient":
                            orient_calls += 1
    return totals, hard, grep_calls, orient_calls


def capture():
    segments = []
    totals, hard, grep_calls, orient_calls = agent_stats()

    segments.append(("out",
        "A real coding agent localizes real bugs — 90 controlled episodes,\n"
        "one model (Claude Haiku 4.5), 10 frozen SWE-bench astropy tasks:\n"
        "\n"
        "    grep navigation    shard navigation    both toolsets\n"
        "    %2d/30 hits          %2d/30 hits          %2d/30 hits\n"
        "\n"
        "on the hardest task (astropy 13398, 4 files):\n"
        "    grep %d/3  —  shard %d/3  —  both %d/3"
        % (totals["grep"], totals["shard"], totals["both"],
           hard.get("grep", 0), hard.get("shard", 0), hard.get("both", 0))))

    segments.append(("out",
        "and the behavioural catch: given both toolsets, the agent chose\n"
        "grep %d times and reposhard_orient %d times in 30 episodes —\n"
        "the capability only pays off when the agent actually orients."
        % (grep_calls, orient_calls)))

    # ---- real indexing run on a tiny real repository
    work = subprocess.run(["mktemp", "-d"], capture_output=True, text=True, check=True).stdout.strip()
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

    segments.append(("out", "how it works: index once, then answer in kilobytes"))
    segments.append(("cmd", "python -m reposhard index ./shop --out shards"))
    proc = subprocess.run(
        [os.path.join(ROOT, ".venv/bin/python"), "-m", "reposhard", "index", work + "/shop", "--out", work + "/shards"],
        capture_output=True, text=True, cwd=work)
    segments.append(("out", proc.stdout.strip()))
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)

    # ---- real MCP tool calls through the real stdio server
    sys.path.insert(0, os.path.join(ROOT, "tests", "host"))
    import mcp_host

    segments.append(("cmd", "python -m reposhard serve stdio --out shards   # any MCP host"))
    server = mcp_host.StdioHost(work + "/shards")
    server.call("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                               "clientInfo": {"name": "demo", "version": "0"}})
    server.notify("notifications/initialized")

    def tool(name, arguments):
        reply = server.call("tools/call", {"name": name, "arguments": arguments})
        return reply.get("result", {}).get("structuredContent", reply)

    try:
        q1 = tool("reposhard_orient", {"query": "checkout total", "k": 5})
        segments.append(("cmd", 'host> reposhard_orient(query="checkout total", k=5)'))
        segments.append(("out", json.dumps(q1, indent=None)[:700]))
        rows = q1.get("rows", [])
        sid = rows[0]["row_id"] if rows else ""
        segments.append(("cmd", 'host> reposhard_blast_radius(symbol_id="%s", depth=2)' % sid))
        q2 = tool("reposhard_blast_radius", {"symbol_id": sid, "depth": 2})
        segments.append(("out", json.dumps(q2, indent=None)[:700]))
    finally:
        server.close()

    # ---- the real agent transcript excerpt, verbatim from the results file
    excerpt = json.load(open(os.path.join(
        ROOT, "bench", "agentbench", "results-final",
        "astropy__astropy-13398--shard--rep0.json")))
    first_orient = None
    for ev in excerpt["transcript"]:
        if ev["role"] == "assistant" and ev["tool_calls"]:
            first_orient = ev["tool_calls"][0]["input"].get("query")
            break
    segments.append(("out",
        "verbatim from the winning 13398 episode — first orient query:\n"
        '    "%s"\n'
        "gold files grep never found: itrs_observed_transforms.py et al.\n"
        "full transcripts committed in bench/agentbench/results-final/" % first_orient))

    segments.append(("out",
        "reproduce: github.com/asdspal/reposhard\n"
        "method + report: bench/agentbench/METHOD.md  REPORT.md"))
    return segments


def main():
    segments = capture()
    with open(os.path.join(ROOT, "demo", "capture.json"), "w") as fh:
        json.dump(segments, fh)
    print("captured", len(segments), "segments")


if __name__ == "__main__":
    main()
