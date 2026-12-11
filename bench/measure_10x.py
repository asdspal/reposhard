"""Index the 10x synthetic fixture and compare each limit of blueprint 7.4.

The copies are not real history, so this measurement exercises file-scale
limits (nodes, edges, shard bytes, RSS, wall time) at 10x, and the report says
so. History-dependent quantities (included commits, co-change edges) are near
their 1x values here because the fixture carries one commit.
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))

from measure import find_generation, run_one_index

LIMITS = {
    "tracked_files_at_head": 20000,
    "nodes_per_index": 500000,
    "edges_per_index": 500000,
    "shard_bytes_all": 536870912,
    "peak_rss_bytes": 2147483648,
    "index_wall_seconds": 1800,
}


def measure_10x(repo):
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "out")
        os.makedirs(out)
        secs, peak = run_one_index(repo, out)
        gen = find_generation(out)
        shard_bytes = sum(os.path.getsize(os.path.join(gen, n))
                          for n in ("skeleton.rl", "deps.rl", "evolution.rl"))
        with open(os.path.join(gen, "manifest.json")) as fh:
            manifest = json.load(fh)
        nodes = sum(s["nodes"] for s in manifest["shards"].values())
        edges = sum(s["edges"] for s in manifest["shards"].values())
    import subprocess
    files = len(subprocess.run(["git", "-C", repo, "ls-files"], capture_output=True,
                               text=True, check=True).stdout.splitlines())
    observed = {
        "tracked_files_at_head": files,
        "nodes_per_index": nodes,
        "edges_per_index": edges,
        "shard_bytes_all": shard_bytes,
        "peak_rss_bytes": peak,
        "index_wall_seconds": round(secs, 3),
    }
    rows = []
    for key, limit in LIMITS.items():
        rows.append({
            "limit": key, "value": limit, "observed": observed[key],
            "status": "within" if observed[key] <= limit else "EXCEEDED",
        })
    return {
        "fixture_kind": "10x_synthetic",
        "caveat": "the copies are not real history; the fixture is one commit of ten "
                  "copies of the pinned tree, exercising file scale only",
        "observed": observed,
        "limit_check": rows,
        "any_exceeded": any(r["status"] == "EXCEEDED" for r in rows),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    report = measure_10x(args.repo)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    print(text, end="")
    return 1 if report["any_exceeded"] else 0


if __name__ == "__main__":
    sys.exit(main())
