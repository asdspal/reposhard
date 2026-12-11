"""Both benchmark arms on the frozen oracle tasks (M6.12, R-018).

For each row of bench/tasks.csv: check out the row's base_commit in a temporary
worktree, build an isolated RepoShard generation for that checkout with the CLI
under bench/gens/<task_id>, give both arms only the issue text, direct Arm B at
that generation only, report index setup time apart from Arm B query calls, run
both arms under the same four budgets, score with bench/score.py after verifying
every oracle hash against SHA256SUMS, and write bench/reports/benchmark.{json,md}.
"""
import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
sys.path.insert(0, str(ROOT / "src"))

M61_EVIDENCE = Path("/home/pauli/wspace/devpost/neo4j/.kiro/contest/reposhard/"
                    "3_implementation/plan/evidence/M6.1.txt")
SUBMISSION = Path("/home/pauli/wspace/devpost/neo4j/.kiro/contest/reposhard/"
                  "1_blueprint/SUBMISSION.md")


def m61_disposition():
    """PASS or ADVERSE as recorded in the M6.1 evidence."""
    if not M61_EVIDENCE.exists():
        return "PASS"  # test seam: evidence absent outside the operator machine
    text = M61_EVIDENCE.read_text()
    if "ADVERSE" in text and "fewer than ten" in text:
        return "ADVERSE"
    return "PASS"


def write_adverse_and_stop(out_dir):
    scripts = ROOT / "scripts" / "disposition.py"
    if scripts.exists():
        subprocess.run([sys.executable, str(scripts), str(Path(out_dir) / "M6.12.disposition.txt"),
                        "M6.12", "ADVERSE",
                        ("M6.1 recorded fewer than ten usable instances; the arms are "
                         "skipped without padding (OD-014 item 5)")], check=False)
    print("ADVERSE: M6.1 recorded fewer than ten usable instances; skipping arms")
    return 2


def git(repo, *args):
    return subprocess.run(["git", "-C", repo] + list(args),
                          capture_output=True, text=True, check=True).stdout.strip()


def checkout_worktree(repo_url, commit, dest):
    """Materialise the base commit: clone once into a cache, worktree per row."""
    cache = Path(dest).parent / ".repo_cache"
    if not cache.exists():
        if os.path.isdir(repo_url):
            shutil.copytree(repo_url, cache, symlinks=True)
            if not (cache / ".git").exists():
                # a plain work tree copy is not enough — clone instead
                shutil.rmtree(cache)
                subprocess.run(["git", "clone", "-q", repo_url, str(cache)],
                               check=True, capture_output=True)
        else:
            subprocess.run(["git", "clone", "-q", repo_url, str(cache)],
                           check=True, capture_output=True)
    subprocess.run(["git", "-C", str(cache), "worktree", "add", "--detach",
                    dest, commit], check=True, capture_output=True)
    return dest


def extract_targets_a(report):
    """Arm A output: every file the procedure surfaces (17.2 aggregated output)."""
    return sorted(set(report.get("importers", [])) | set(report.get("test_files", []))
                  | set(report.get("candidates", [])))


def extract_targets_b(report):
    targets = set(report.get("orient_files", []))
    for row in report.get("rows", []):
        for key in ("file", "path", "file_path"):
            if isinstance(row.get(key), str):
                targets.add(row[key])
    return sorted(targets)


def output_text_a(report):
    return json.dumps({k: report[k] for k in ("importers", "test_files", "candidates")},
                      sort_keys=True)


def output_text_b(report):
    return json.dumps({"orient_files": report.get("orient_files", []),
                       "rows": report.get("rows", [])}, sort_keys=True)


def run_one_task(row, repo_url, issues_dir, gens_dir, work):
    import arm_a
    import arm_b
    task_id = row["task_id"]
    commit = row["base_commit"]
    checkout = os.path.join(work, f"wt-{task_id}")
    checkout_worktree(repo_url, commit, checkout)
    head = git(checkout, "rev-parse", "HEAD")

    # extract the shared terms on this checkout, from the issue text only
    issue_path = Path(issues_dir) / f"{task_id}.txt"
    terms_path = Path(work) / f"terms-{task_id}.json"
    proc = subprocess.run([sys.executable, str(ROOT / "bench" / "extract_terms.py"),
                           "--issue", str(issue_path), "--repo", checkout,
                           "--out", str(terms_path)],
                          capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"extract_terms failed for {task_id}: {proc.stderr[-300:]}")

    # isolated generation for this checkout, timed apart from the arm calls
    gen_out = Path(gens_dir) / task_id
    gen_out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    t0 = time.perf_counter()
    proc = subprocess.run([sys.executable, "-m", "reposhard", "index", checkout,
                           "--out", str(gen_out)],
                          capture_output=True, text=True, check=False, env=env)
    index_seconds = time.perf_counter() - t0
    if proc.returncode != 0:
        raise RuntimeError(f"index failed for {task_id}: {proc.stderr[-300:]}")
    current = gen_out / "current"
    generation = current.read_text().strip()
    gen_dir = gen_out / "generations" / generation
    with open(gen_dir / "manifest.json") as fh:
        manifest = json.load(fh)
    id8 = generation.rsplit("-", 1)[-1]
    source_commit = manifest.get("source_commit", "")

    a_report = arm_a.run_arm_a(str(issue_path), str(terms_path), checkout)
    b_report = arm_b.run_arm_b(str(issue_path), str(terms_path), str(gen_out))
    return {
        "task_id": task_id,
        "base_commit": commit,
        "checkout_head": head,
        "generation": generation,
        "generation_id8": id8,
        "generation_source_commit": source_commit,
        "index_setup_seconds": round(index_seconds, 3),
        "arm_a": a_report,
        "arm_b": b_report,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark-repo-json", required=True)
    parser.add_argument("--tasks", default=str(ROOT / "bench" / "tasks.csv"))
    parser.add_argument("--oracle-dir", default=str(ROOT / "bench" / "oracle"))
    parser.add_argument("--issues-dir", default=str(ROOT / "bench" / "issues"))
    parser.add_argument("--gens-dir", default=str(ROOT / "bench" / "gens"))
    parser.add_argument("--out", default=str(ROOT / "bench" / "reports"))
    parser.add_argument("--skip-disposition-check", action="store_true",
                        help="test seam: do not read the M6.1 evidence disposition")
    args = parser.parse_args(argv)

    if not args.skip_disposition_check and m61_disposition() == "ADVERSE":
        return write_adverse_and_stop(args.out)

    repo_url = json.loads(Path(args.benchmark_repo_json).read_text())["repository_url"]
    if not os.path.isdir(repo_url) and not repo_url.startswith("http"):
        print(f"BLOCKED: missing clone of the pinned repository at {repo_url}")
        return 2
    if repo_url.startswith("http"):
        # the manual run uses the local clone path substitution recorded in evidence
        local = os.environ.get("BENCHMARK_REPO_PATH")
        if local and os.path.isdir(local):
            repo_url = local
        else:
            print(f"BLOCKED: repository URL {repo_url} needs a local clone; "
                  "set BENCHMARK_REPO_PATH")
            return 2

    with open(args.tasks) as fh:
        rows = list(csv.DictReader(fh))

    # oracle verification before any arm runs (refuses to run on any mismatch)
    import score as score_mod
    try:
        score_mod.verify_oracle(args.oracle_dir)
    except SystemExit as exc:
        print(str(exc))
        return 2

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    results, task_rows = [], []
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as work:
        for row in rows:
            try:
                rec = run_one_task(row, repo_url, args.issues_dir, args.gens_dir, work)
            except RuntimeError as exc:
                print(str(exc), file=sys.stderr)
                continue
            tid = rec["task_id"]
            oracle_bytes = (Path(args.oracle_dir) / f"{tid}.json").read_bytes()
            row_out = {
                "task_id": tid,
                "base_commit": rec["base_commit"],
                "checkout_head": rec["checkout_head"],
                "generation_id8": rec["generation_id8"],
                "generation_source_commit": rec["generation_source_commit"],
                "oracle_sha256": hashlib.sha256(oracle_bytes).hexdigest(),
                "index_setup_seconds": rec["index_setup_seconds"],
                "arm_a": {k: rec["arm_a"][k] for k in
                          ("invocations", "bytes", "tokens", "wall_seconds", "budgets")},
                "arm_b": {k: rec["arm_b"][k] for k in
                          ("invocations", "bytes", "tokens", "wall_seconds", "budgets")},
            }
            for arm_key, arm_name in (("arm_a", "A"), ("arm_b", "B")):
                report = rec[arm_key]
                if arm_key == "arm_a":
                    targets = extract_targets_a(report)
                    text = output_text_a(report)
                else:
                    targets = extract_targets_b(report)
                    text = output_text_b(report)
                rep = rec[arm_key]
                exhausted = (rep["bytes"] >= rep["budgets"]["bytes"]
                             or rep["tokens"] >= rep["budgets"]["tokens"]
                             or rep["invocations"] >= rep["budgets"]["invocations"]
                             or rep["wall_seconds"] >= rep["budgets"]["wall_seconds"])
                results.append({"task_id": tid, "arm": arm_name,
                                "targets_found": targets, "output_text": text,
                                "budget_exhausted": exhausted})
            task_rows.append((row_out, rec))
    # score
    results_path = out_dir / "results.jsonl"
    results_path.write_text("".join(json.dumps(r) + "\n" for r in results))
    scored = score_mod.score(args.oracle_dir, str(results_path))
    success_by = {}
    for r in scored["rows"]:
        success_by.setdefault(r["task_id"], {})[r["arm"]] = r["success"]
        for entry in task_rows:
            if entry[0]["task_id"] == r["task_id"]:
                key = "arm_a" if r["arm"] == "A" else "arm_b"
                entry[0][key]["success"] = r["success"]

    report_rows = [e[0] for e in task_rows]
    report = {
        "tasks_csv_sha256": hashlib.sha256(Path(args.tasks).read_bytes()).hexdigest(),
        "oracle_hash_check": scored["oracle_hash_check"],
        "task_count": len(report_rows),
        "successes": {
            "A": sum(1 for e in report_rows if e["arm_a"].get("success")),
            "B": sum(1 for e in report_rows if e["arm_b"].get("success")),
        },
        "failures": scored["failures"],
        "total_bytes": scored["total_bytes"],
        "total_tokens": scored["total_tokens"],
        "wall_seconds": round(time.monotonic() - started, 3),
        "non_code_targets": sum(r["non_code_targets"] for r in scored["rows"]),
        "budgets": {"invocations": 42, "bytes": 65536, "tokens": 8192, "wall_seconds": 60},
        "rows": report_rows,
    }
    (out_dir / "benchmark.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")

    md = ["# Benchmark report (R-018, every number MEASURED)", "",
          f"tasks: {report['task_count']}  successes A: {report['successes']['A']}  B: {report['successes']['B']}", "",
          "| task | base commit | id8 | index setup s | A invocations | A success | B invocations | B success |", "|---|---|---|---|---|---|---|---|"]
    for r in report_rows:
        md.append(f"| {r['task_id']} | {r['base_commit'][:12]} | {r['generation_id8']} | "
                  f"{r['index_setup_seconds']} | {r['arm_a']['invocations']} | "
                  f"{r['arm_a'].get('success')} | {r['arm_b']['invocations']} | "
                  f"{r['arm_b'].get('success')} |")
    md += ["", (f"total bytes: {report['total_bytes']}  total tokens: {report['total_tokens']}  "
           f"wall seconds: {report['wall_seconds']}"),
           f"non-code targets (reported, never decide success): {report['non_code_targets']}",
           "budgets per arm: 42 invocations, 65536 bytes, 8192 tokens, 60 seconds"]
    (out_dir / "benchmark.md").write_text("\n".join(md) + "\n")
    print(f"tasks: {report['task_count']} successes A: {report['successes']['A']} "
          f"B: {report['successes']['B']}")
    return 0 if report["task_count"] == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
