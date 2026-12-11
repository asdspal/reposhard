#!/usr/bin/env python3
"""Co-change pair labels for R-023 (blueprint 17.4, OD-003 item 9).

Population: Python-Python pairs (both .py at HEAD) with count of at least 3 in
evolution.rl and no direct IMPORTS link in either direction — the AST link rule
of 7.0a only; the regex link probe of 7.2 is never used. Sample: sorted by weight
descending, then by the path pair (lexicographically smaller path first); the
first 30. Fewer than 30 records ADVERSE through scripts/disposition.py; the
sample is not shrunk. The author labels are read from bench/labels/pairs.csv,
written before the run; the report carries the label file hash.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path


def scan_shards(shards):
    """Read the population from the sample shards (evolution.rl + deps.rl)."""
    import os

    import relate
    gen_dir = resolve_generation(shards)
    db = relate.connect(os.path.join(gen_dir, "evolution.rl"))
    rows = list(db.execute(
        "MATCH (a:File)-[r:CO_CHANGED_WITH]->(b:File) "
        "RETURN a.path AS pa, b.path AS pb, r.count AS count, r.weight AS weight, "
        "a.exists_at_head AS a_head, b.exists_at_head AS b_head"))
    db.close()
    linked = set()
    db = relate.connect(os.path.join(gen_dir, "deps.rl"))
    for row in db.execute("MATCH (x:File)-[:IMPORTS]->(y:File) RETURN x.path AS x, y.path AS y"):
        linked.add((row["x"], row["y"]))
    db.close()
    out = []
    for row in rows:
        pa, pb = row["pa"], row["pb"]
        out.append({"a": pa, "b": pb, "count": row["count"],
                    "weight": row["weight"], "linked": (pa, pb) in linked or (pb, pa) in linked,
                    "at_head": bool(row["a_head"]) and bool(row["b_head"])})
    return {"pairs": out}


def resolve_generation(shards):
    """The generation directory of the shard set: shards/generations/<name of current>."""
    import os
    current = os.path.join(shards, "current")
    if os.path.isfile(current):
        with open(current) as fh:
            name = fh.read().strip()
        return os.path.join(shards, "generations", name)
    return shards


def select(population):
    """Apply the population filter and the deterministic sample order.

    Pairs are unordered: both directions normalize to the lexicographically
    smaller path first and duplicates merge (the larger count/weight stands)."""
    merged = {}
    for p in population["pairs"]:
        key = tuple(sorted([p["a"], p["b"]]))
        if key in merged:
            merged[key]["count"] = max(merged[key]["count"], p["count"])
            merged[key]["weight"] = max(merged[key]["weight"], p["weight"])
            merged[key]["linked"] = merged[key]["linked"] or p["linked"]
        else:
            merged[key] = {"a": key[0], "b": key[1], "count": p["count"],
                           "weight": p["weight"], "linked": p["linked"],
                           "at_head": p.get("at_head", True)}
    eligible = [p for p in merged.values() if not p["linked"]
                and p.get("at_head", True)
                and p["a"].endswith(".py") and p["b"].endswith(".py") and p["count"] >= 3]
    eligible.sort(key=lambda p: (-p["weight"], p["a"], p["b"]))
    return eligible


def build_report(population, labels_path, evidence_path=None, root=None):
    eligible = select(population)
    count = len(eligible)
    adverse = count < 30
    sample = [] if adverse else eligible[:30]
    labels_sha = None
    lp = Path(labels_path)
    if lp.exists():
        labels_sha = hashlib.sha256(lp.read_bytes()).hexdigest()
    report = {
        "population": count,
        "sample": sample,
        "disposition": "ADVERSE" if adverse else "PASS",
        "labels_sha256": labels_sha,
    }
    if adverse and evidence_path and root:
        subprocess.run(
            [sys.executable, str(Path(root) / "scripts" / "disposition.py"), str(evidence_path),
             "M6.7", "ADVERSE",
             (f"T-023 population count {count} below 30; the sample is not shrunk "
              "and the pytest scoring step is skipped")],
            check=False)
    return report


def write_text_report(report, labels_path, out_path):
    """The canonical R-023 report: sample size, count per label, population, label hash."""
    import csv
    label_rows = []
    lp = Path(labels_path)
    if lp.exists():
        with open(lp) as fh:
            label_rows = list(csv.DictReader(fh))
    counts = {}
    for row in label_rows:
        counts[row["label"]] = counts.get(row["label"], 0) + 1
    lines = [
        "R-023 co-change pair labelling report (blueprint 17.4)",
        f"population size: {report['population']}",
        f"sample size: {len(report['sample'])}",
        f"disposition: {report['disposition']}",
        f"label file sha256: {report['labels_sha256']}",
        "labels are written by the author (A-003) by reading the co-change commits",
        "",
        "count per label:",
    ]
    for label in sorted(counts):
        lines.append(f"  {label}: {counts[label]}")
    lines.append("")
    lines.append("sample rows (path pair, count, weight, label):")
    by_pair = {(r["a"], r["b"]): r for r in label_rows}
    for pair in report["sample"]:
        row = by_pair.get((pair["a"], pair["b"]))
        label = row["label"] if row else "UNLABELLED"
        lines.append(f"  {pair['a']} <-> {pair['b']} count={pair['count']} "
                     f"weight={pair['weight']:.4f} label={label}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="select and report R-023 co-change pair labels")
    parser.add_argument("--shards", default=None, help="shard directory with a current generation")
    parser.add_argument("--population-fixture", default=None, help="test seam: population JSON")
    parser.add_argument("--labels", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--evidence", required=True)
    args = parser.parse_args()
    if args.population_fixture:
        population = json.loads(Path(args.population_fixture).read_text())
    elif args.shards:
        population = scan_shards(args.shards)
    else:
        print("either --shards or --population-fixture is required", file=sys.stderr)
        return 2
    root = Path(__file__).resolve().parent.parent
    report = build_report(population, args.labels, args.evidence, root)
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_text_report(report, args.labels,
                      Path(__file__).resolve().parent / "reports" / "pair_labels_R023_results.txt")
    print(f"population: {report['population']} disposition: {report['disposition']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
