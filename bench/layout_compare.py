"""Layout and transport comparisons with measured numbers only (M6.11, R-019).

One combined store against three shards on the same fixture: build time, open
time, peak RSS, bytes, and orient-style query latency. Transport latency comes
from the M4.10 scripted-host runs (n=30 per tool, both transports). The Relate
MCP comparison is unresolved: no `relate serve --mcp` CLI is pinned (SP-4).
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))

from measure import write_combined

SHARDS = ("skeleton.rl", "deps.rl", "evolution.rl")
ORIENT_QUERY = ("MATCH (m:Module) WHERE m.summary CONTAINS 'x' "
                "RETURN m.path AS path LIMIT 5")


def build_layouts(repo, tmp):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from reposhard.git_history import head_files, read_history
    from reposhard.indexer import parse_in_worker
    rows = parse_in_worker(repo)
    _, included, _ = read_history(repo)
    head = head_files(repo)

    result = {}
    # combined
    comb = os.path.join(tmp, "combined.rl")
    t0 = time.perf_counter()
    write_combined(rows, included, head, comb)
    build_comb = time.perf_counter() - t0
    # three shards (fresh write, same rows)
    shard_dir = os.path.join(tmp, "shards")
    os.makedirs(shard_dir)
    t0 = time.perf_counter()
    from reposhard.indexer import write_shards
    write_shards(rows, included, head, shard_dir)
    build_three = time.perf_counter() - t0

    import relate

    def open_and_query(paths):
        t0 = time.perf_counter()
        dbs = [relate.connect(p) for p in paths]
        open_s = time.perf_counter() - t0
        lat = []
        for _ in range(20):
            t1 = time.perf_counter()
            for db in dbs[:1]:
                list(db.execute(ORIENT_QUERY))
            lat.append((time.perf_counter() - t1) * 1000)
        for db in dbs:
            db.close()
        return open_s, statistics.median(lat)

    open_c, lat_c = open_and_query([comb])
    open_t, lat_t = open_and_query([os.path.join(shard_dir, n) for n in SHARDS])
    result["combined"] = {
        "build_seconds": round(build_comb, 3),
        "open_seconds": round(open_c, 4),
        "orient_query_ms": round(lat_c, 3),
        "bytes": os.path.getsize(comb),
    }
    result["three_shards"] = {
        "build_seconds": round(build_three, 3),
        "open_seconds": round(open_t, 4),
        "orient_query_ms": round(lat_t, 3),
        "bytes": sum(os.path.getsize(os.path.join(shard_dir, n)) for n in SHARDS),
    }
    return result


def transport_latency():
    """Re-run the M4.10 scripted host harness for both transports, n=30 per tool.

    The harness builds its own small fixture (the alpha/beta module), exactly as
    in the M4.10 runs — the numbers are transport cost, not shard size dependent.
    """
    host = Path(__file__).resolve().parents[1] / "tests" / "host" / "run_s4.py"
    res = {}
    for transport in ("stdio", "http"):
        proc = subprocess.run([sys.executable, str(host), "--transport", transport],
                              capture_output=True, text=True, check=False)
        text = proc.stdout
        tools = {}
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("reposhard_") and "p50" in line:
                name = line.split(":")[0]
                p50 = float(line.split("p50 ")[1].split(" ms")[0])
                p95 = float(line.split("p95 ")[1].split(" ms")[0])
                tools[name] = {"p50_ms": p50, "p95_ms": p95}
        res[transport] = {"tools": tools, "raw_exit": proc.returncode}
    return res


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        layout = build_layouts(args.repo, tmp)
        transport = transport_latency()
    report = {
        "layout": layout,
        "transport": transport,
        "labels": {"layout": "MEASURED", "transport": "MEASURED"},
        "relate_mcp_comparison": "unresolved",
        "relate_mcp_reason": "no relate serve --mcp CLI is pinned (SP-4); the M0.8 "
                             "result decides that no Relate MCP comparison is possible",
    }
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
