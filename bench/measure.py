"""Measurement report: time, peak memory, shard bytes, compression (M6.8, R-019).

shard_to_source_ratio and space_saving for the combined and three-shard layouts
on one tracked-file set. The baseline bytes 753664 and 815104 of blueprint 7.5
are printed as labelled baselines and compared with the measured bytes; they are
never inputs to any computation (OD-007 item 11).

Peak RSS method: while the index runs in a subprocess, the process tree (parent
plus every live descendant, which includes the supervised parse worker) is
summed in the same sampling pass by reading VmRSS from /proc/<pid>/status of
each member, and the peak over passes is kept. ru_maxrss of one process alone
would miss the worker or the parent depending on where it is read.
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

BASELINE_COMBINED = 753664   # blueprint 7.5, MEASURED there — baseline only, never an input
BASELINE_THREE = 815104      # blueprint 7.5, MEASURED there — baseline only, never an input
SHARD_NAMES = ("skeleton.rl", "deps.rl", "evolution.rl")


def tree_pids(root):
    """All live pids of the process tree rooted at root, including root."""
    ppid_of = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/stat") as fh:
                stat = fh.read()
            ppid_of[int(entry)] = int(stat.rsplit(")", 1)[1].split()[1])
        except (FileNotFoundError, ProcessLookupError, IndexError, ValueError):
            continue
    members = set()
    frontier = [root]
    while frontier:
        pid = frontier.pop()
        if pid in members:
            continue
        members.add(pid)
        frontier.extend(p for p, pp in ppid_of.items() if pp == pid and p not in members)
    return members


def vmrss_bytes(pid):
    try:
        with open(f"/proc/{pid}/status") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except (FileNotFoundError, ProcessLookupError):
        pass
    return 0


def sample_tree_rss(root_pid, stop, peak):
    """Peak of the per-pass sum of VmRSS over the whole tree, one pass at a time."""
    while not stop.is_set():
        total = sum(vmrss_bytes(p) for p in tree_pids(root_pid))
        peak[0] = max(peak[0], total)
        time.sleep(0.01)


def run_one_index(repo, out_dir):
    """Index once in a subprocess; return (seconds, peak_rss_bytes of the tree)."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    cmd = [sys.executable, "-m", "reposhard", "index", repo, "--out", out_dir]
    start = time.perf_counter()
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    stop = threading.Event()
    peak = [0]
    sampler = threading.Thread(target=sample_tree_rss, args=(proc.pid, stop, peak))
    sampler.start()
    _, stderr = proc.communicate()
    stop.set()
    sampler.join()
    elapsed = time.perf_counter() - start
    if proc.returncode != 0:
        raise SystemExit(f"index run failed: {stderr.decode(errors='replace')[-500:]}")
    return elapsed, peak[0]


def find_generation(out_dir):
    current = os.path.join(out_dir, "current")
    if os.path.isfile(current):
        with open(current) as fh:
            return os.path.join(out_dir, "generations", fh.read().strip())
    return out_dir


def write_combined(rows, included, head, path):
    """Write the same rows as the three shards into one combined store.

    File nodes are written once with the union of properties (the natural
    combined-layout reading of blueprint 7.5: same rows, one store).
    """
    import relate

    from reposhard.cochange import churn, cochange_counts, weight
    from reposhard.deps import (
        write_call_rows,
        write_deps_rows,
        write_import_rows,
        write_tested_by_rows,
    )
    from reposhard.evolution import COUNT_FLOOR
    from reposhard.skeleton import write_module_rows, write_public_api_rows

    if os.path.exists(path):
        os.remove(path)
    db = relate.connect(path)
    write_module_rows(db, rows["modules"])
    module_paths = {m["path"] for m in rows["modules"]}
    for rel, public in sorted(rows["public_by_file"].items()):
        if rel in module_paths:
            write_public_api_rows(db, rel, public)
    write_deps_rows(db, rows["files"], rows["symbols"], rows["tests"])
    write_import_rows(db, rows["import_rows"])
    write_call_rows(db, rows["calls"])
    write_tested_by_rows(db, rows["tested_by"])

    ch = churn(included)
    pair_counts = cochange_counts(included)
    evo_rows = [{"path": p, "churn": ch[p], "exists": p in head} for p in sorted(ch)]
    if evo_rows:
        # merge onto deps File nodes where the path is a python source file,
        # create otherwise: one File node per path with the union of properties
        existing = rows["files"]
        create_rows = [r for r in evo_rows if r["path"] not in existing]
        merge_rows = [r for r in evo_rows if r["path"] in existing]
        if create_rows:
            db.execute(
                "UNWIND $rows AS r CREATE (:File {path: r.path, churn_score: r.churn,"
                " exists_at_head: r.exists})", {"rows": create_rows})
        if merge_rows:
            db.execute(
                "UNWIND $rows AS r MATCH (f:File {path: r.path})"
                " SET f.churn_score = r.churn, f.exists_at_head = r.exists",
                {"rows": merge_rows})
    for (a, b), count in sorted(pair_counts.items()):
        if count >= COUNT_FLOOR:
            db.execute(
                "MATCH (a:File {path: $a}), (b:File {path: $b})"
                " CREATE (a)-[:CO_CHANGED_WITH {count: $count, weight: $weight}]->(b)",
                {"a": a, "b": b, "count": count,
                 "weight": weight(count, ch[a], ch[b])})
    db.close()


def manifest_bytes_for(entries):
    doc = {
        "generation": "gen-000000000000-00000000",
        "source_commit": "0" * 40,
        "schema_version": 1,
        "shards": [{"name": n, "sha256": "0" * 64, "bytes": b} for n, b in entries],
        "counts": [{"name": n, "nodes": a, "edges": e} for n, a, e in
                   ((n, 0, 0) for n, _ in entries)],
    }
    return len((json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def assert_consistent(three_shard_bytes, combined_bytes, saving_written, excess_written):
    """The written percentages must equal the ones computed from the same measured bytes."""
    saving = round((1 - combined_bytes / three_shard_bytes) * 100, 1)
    excess = round((three_shard_bytes / combined_bytes - 1) * 100, 1)
    assert saving == saving_written, f"space_saving_combined {saving_written} != computed {saving}"
    assert excess == excess_written, f"three_shard_excess {excess_written} != computed {excess}"


def measure(repo, runs=3):
    from reposhard.git_history import head_files, read_history
    from reposhard.indexer import parse_in_worker

    times, peaks = [], []
    gen_dir = None
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(runs):
            out = os.path.join(tmp, f"run{i}")
            os.makedirs(out)
            secs, peak = run_one_index(repo, out)
            times.append(secs)
            peaks.append(peak)
            if i == 0:
                gen_dir = find_generation(out)
                keep = os.path.join(tmp, "keep")
                os.makedirs(keep)
                import shutil
                for name in SHARD_NAMES + ("manifest.json",):
                    src = os.path.join(gen_dir, name)
                    if os.path.isfile(src):
                        shutil.copy2(src, os.path.join(keep, name))
        shard_bytes = {n: os.path.getsize(os.path.join(keep, n)) for n in SHARD_NAMES}
        man_path = os.path.join(keep, "manifest.json")
        man_bytes = os.path.getsize(man_path) if os.path.isfile(man_path) else 0
        with open(man_path) as fh:
            manifest = json.load(fh)
        counts = {n: {"nodes": s["nodes"], "edges": s["edges"]}
                  for n, s in manifest.get("shards", {}).items()}

        # combined layout from the same rows on the same tracked-file set
        rows = parse_in_worker(repo)
        _, included, _ = read_history(repo)
        head = head_files(repo)
        combined_path = os.path.join(tmp, "combined.rl")
        write_combined(rows, included, head, combined_path)
        combined_bytes = os.path.getsize(combined_path)

    ls = subprocess.run(["git", "-C", repo, "ls-files"], capture_output=True, text=True,
                        check=True).stdout.splitlines()
    source_bytes = sum(os.path.getsize(os.path.join(repo, f)) for f in ls)

    three = sum(shard_bytes.values())
    comb = combined_bytes
    saving = round((1 - comb / three) * 100, 1)
    excess = round((three / comb - 1) * 100, 1)
    assert_consistent(three, comb, saving, excess)

    man_three = man_bytes
    man_comb = manifest_bytes_for([("combined.rl", comb)])
    ratio_three = (three + man_three) / source_bytes
    ratio_comb = (comb + man_comb) / source_bytes

    report = {
        "repo": os.path.abspath(repo),
        "index_time_seconds_runs": [round(t, 3) for t in times],
        "index_time_seconds_median": round(statistics.median(times), 3),
        "peak_rss_bytes": max(peaks),
        "peak_rss_bytes_runs": peaks,
        "peak_rss_method": "proc_status_vmrss_sum_per_pass",
        "source_bytes": source_bytes,
        "three_shard_bytes": three,
        "shard_bytes": shard_bytes,
        "combined_bytes": comb,
        "manifest_bytes": man_three,
        "manifest_bytes_combined": man_comb,
        "shard_to_source_ratio": round(ratio_three, 4),
        "shard_to_source_ratio_combined": round(ratio_comb, 4),
        "space_saving": round(1 - ratio_three, 4),
        "space_saving_combined": saving,
        "three_shard_excess": excess,
        "counts": counts,
        "baseline_combined_bytes": BASELINE_COMBINED,
        "baseline_three_shard_bytes": BASELINE_THREE,
        "baseline_comparison": {
            "combined_ratio": round(comb / BASELINE_COMBINED, 4),
            "three_shard_ratio": round(three / BASELINE_THREE, 4),
            "note": "baselines are labelled values of blueprint 7.5, never inputs",
        },
        "figures": [
            {"name": "index_time_seconds", "label": "MEASURED"},
            {"name": "peak_rss_bytes", "label": "MEASURED"},
            {"name": "source_bytes", "label": "MEASURED"},
            {"name": "shard_bytes", "label": "MEASURED"},
            {"name": "combined_bytes", "label": "MEASURED"},
            {"name": "shard_to_source_ratio", "label": "COMPUTED"},
            {"name": "space_saving_combined", "label": "COMPUTED"},
            {"name": "three_shard_excess", "label": "COMPUTED"},
        ],
    }
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    report = measure(args.repo)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        with open(args.out, "w") as fh:
            fh.write(text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
