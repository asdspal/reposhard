"""Run the agent-ability matrix: 10 frozen tasks x 2 arms, real LLM episodes."""
import argparse
import csv
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench" / "agentbench"))
sys.path.insert(0, str(ROOT / "src"))

import os

import harness

BARE = Path(os.environ.get("AGENTBENCH_BARE", "/tmp/agentbench/astropy.git"))


def norm(path):
    return path.strip().lstrip("./").strip("/")


def score(submitted, gold):
    if submitted is None:
        return {"hit": 0, "recall": 0.0, "precision": 0.0, "n_submitted": 0}
    sub = {norm(p) for p in submitted.get("paths", [])}
    goldset = {norm(g) for g in gold}
    inter = sub & goldset
    return {
        "hit": int(bool(inter)),
        "recall": round(len(inter) / len(goldset), 4) if goldset else 0.0,
        "precision": round(len(inter) / len(sub), 4) if sub else 0.0,
        "n_submitted": len(sub),
        "missing": sorted(goldset - inter),
        "extra": sorted(sub - goldset),
    }


def worktree(commit, dest):
    dest = Path(dest)
    if dest.exists():
        return dest
    subprocess.run(["git", "-C", str(BARE), "worktree", "add", "--detach",
                    str(dest), commit], check=True, capture_output=True)
    return dest


def run_cell(task_row, arm, work_root, out_dir, rep=0):
    task_id = task_row["task_id"]
    issue = (ROOT / task_row["issue_path"]).read_text(encoding="utf-8")
    oracle = json.loads((ROOT / "bench" / "oracle" / f"{task_id}.json").read_text())
    gold = [e["path"] for e in oracle["expected_source_files"] if e["kind"] == "code"]
    wt = worktree(task_row["base_commit"], Path(work_root) / f"wt-{task_id}")
    gens_dir = ROOT / "bench" / "gens" / task_id
    record = harness.run_agent(arm, issue, wt, gens_dir=gens_dir)
    record["task_id"] = task_id
    record["base_commit"] = task_row["base_commit"]
    record["gold"] = gold
    record["score"] = score(record.get("submitted"), gold)
    out = Path(out_dir) / f"{task_id}--{arm}--rep{rep}.json"
    out.write_text(json.dumps(record, indent=1))
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", default="/tmp/agentbench/work")
    parser.add_argument("--out", default=str(ROOT / "bench" / "agentbench" / "results"))
    parser.add_argument("--tasks", default=None, help="comma subset of task ids")
    parser.add_argument("--arms", default="grep,shard")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--reps", type=int, default=1)
    args = parser.parse_args()

    rows = list(csv.DictReader(open(ROOT / "bench" / "tasks.csv")))
    if args.tasks:
        keep = set(args.tasks.split(","))
        rows = [r for r in rows if r["task_id"] in keep]
    arms = args.arms.split(",")
    Path(args.out).mkdir(parents=True, exist_ok=True)
    Path(args.work).mkdir(parents=True, exist_ok=True)

    # materialise worktrees serially first (git worktree is not parallel-safe)
    for row in rows:
        worktree(row["base_commit"], Path(args.work) / f"wt-{row['task_id']}")

    cells = [(row, arm, rep) for row in rows for arm in arms for rep in range(args.reps)]
    t0 = time.perf_counter()
    done = []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futs = {pool.submit(run_cell, row, arm, args.work, args.out, rep): (row["task_id"], arm, rep)
                for row, arm, rep in cells}
        for fut in futs:
            tid, arm, rep = futs[fut]
            try:
                rec = fut.result()
                done.append(rec)
                print(f"[done] {tid} {arm} rep{rep}: hit={rec['score']['hit']} "
                      f"steps={rec['steps']} tok={rec['usage']['inputTokens']}+"
                      f"{rec['usage']['outputTokens']} wall={rec['wall_seconds']}s", flush=True)
            except Exception as exc:
                print(f"[FAIL] {tid} {arm} rep{rep}: {type(exc).__name__}: {exc}", flush=True)
    print(f"matrix complete in {time.perf_counter() - t0:.0f}s, {len(done)}/{len(cells)} cells")
    return 0


if __name__ == "__main__":
    sys.exit(main())
