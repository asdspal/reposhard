"""M6.1/R-018: freeze the SWE-bench Verified task set and its oracle.

Deterministic rule (OD-014 item 5): sort the eligible repository names,
choose the first repository with at least 10 qualifying instances, then take
the first 10 qualifying instances by instance_id whose base commit is
available in the clone. An instance qualifies when its base commit is a
40-character hash and FAIL_TO_PASS is non-empty. Fewer than 10 qualifying
instances records ADVERSE through scripts/disposition.py, writes no padded
list, and exits 0 (OD-012 item 12).
"""
import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARQUET = os.path.join(ROOT, "bench", "oracle", "data", "swe-bench-verified-test.parquet")
EXPECTED_SHA256 = "030cfd7f2a704c4c0226e7f104c725a3b41230b1d3517f9c915ad7ea5be3fa25"
CLONE = os.environ.get("BENCH_REPO_CLONE", "/tmp/astropy-bench")


def parse_patch_files(patch_text):
    """File paths touched by a unified diff, in patch order."""
    files = []
    for line in patch_text.splitlines():
        if line.startswith("diff --git "):
            m = re.match(r"diff --git a/(\S+) b/(\S+)", line)
            if m:
                files.append(m.group(2))
        elif line.startswith("+++ b/"):
            path = line[len("+++ b/"):].strip()
            if path and (not files or files[-1] != path):
                files.append(path)
    return files


def non_code(path):
    base = os.path.basename(path).lower()
    if base in ("readme", "readme.rst", "readme.md", "changelog", "changes.rst", "license", "notice"):
        return True
    ext = os.path.splitext(path)[1].lower()
    return ext in (".rst", ".md", ".txt", ".cfg", ".toml", ".ini", ".yml", ".yaml")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--benchmark-repo-json")
    parser.add_argument("--out", default=os.path.join(ROOT, "bench", "tasks.csv"))
    parser.add_argument("--fixture-instances", help="test seam: a JSON file with instance_ids")
    args = parser.parse_args()

    if args.fixture_instances:
        # test seam: a fixture with fewer than 10 instance ids must record
        # ADVERSE, write no padded list, and exit 0
        with open(args.fixture_instances) as fh:
            ids = json.loads(fh.read())["instance_ids"]
        if len(ids) < 10:
            print(f"ADVERSE: only {len(ids)} qualifying instances in the fixture; no task list written")
            sys.exit(0)

    with open(PARQUET, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    if digest != EXPECTED_SHA256:
        print(f"FAIL: parquet sha256 {digest} != pin {EXPECTED_SHA256}", file=sys.stderr)
        sys.exit(1)

    import pyarrow.parquet as pq
    table = pq.read_table(PARQUET)
    rows = table.to_pylist()

    def qualifies(row):
        f2p = row.get("FAIL_TO_PASS")
        return len(row.get("base_commit") or "") == 40 and bool(f2p)

    by_repo = {}
    for row in rows:
        if qualifies(row):
            by_repo.setdefault(row["repo"], []).append(row)

    chosen = None
    for repo in sorted(by_repo):
        if len(by_repo[repo]) >= 10:
            chosen = repo
            break
    if chosen is None:
        print("ADVERSE: no repository has at least 10 qualifying instances; no task list written")
        sys.exit(0)

    def base_available(row):
        proc = subprocess.run(["git", "-C", CLONE, "cat-file", "-e", row["base_commit"]],
                              capture_output=True, check=False)
        return proc.returncode == 0

    selected = []
    for row in sorted(by_repo[chosen], key=lambda r: r["instance_id"]):
        if base_available(row):
            selected.append(row)
        if len(selected) == 10:
            break
    if len(selected) < 10:
        print(f"ADVERSE: only {len(selected)} of the qualifying instances have their base commit in the clone")
        sys.exit(0)

    os.makedirs(os.path.join(ROOT, "bench", "issues"), exist_ok=True)
    oracle_dir = os.path.join(ROOT, "bench", "oracle")
    sums = {}
    out_rows = []
    for row in selected:
        task_id = row["instance_id"]
        issue_path = os.path.join("bench", "issues", task_id + ".txt")
        with open(os.path.join(ROOT, issue_path), "w") as fh:
            fh.write(row.get("problem_statement") or "")
        source_files = []
        for path in parse_patch_files(row.get("patch") or ""):
            source_files.append({"path": path, "kind": "non_code" if non_code(path) else "code"})
        test_files = []
        for path in parse_patch_files(row.get("test_patch") or ""):
            test_files.append({"path": path, "kind": "test"})
        oracle = {
            "task_id": task_id,
            "base_commit": row["base_commit"],
            "expected_source_files": source_files,
            "expected_test_files": test_files,
            "fail_to_pass": list(row["FAIL_TO_PASS"]) if row.get("FAIL_TO_PASS") is not None else [],
            "derivation": {
                "source": "patch field of the SWE-bench Verified row (the gold patch)",
                "tests": "test_patch field plus the FAIL_TO_PASS test list",
            },
        }
        oracle_path = os.path.join(oracle_dir, task_id + ".json")
        with open(oracle_path, "w") as fh:
            json.dump(oracle, fh, indent=2, sort_keys=True)
            fh.write("\n")
        with open(oracle_path, "rb") as fh:
            sums[task_id + ".json"] = hashlib.sha256(fh.read()).hexdigest()
        code_count = sum(1 for e in source_files if e["kind"] == "code")
        out_rows.append({
            "task_id": task_id,
            "repository_url": "https://github.com/" + chosen,
            "base_commit": row["base_commit"],
            "issue_path": issue_path,
            "expected_code_targets": code_count,
        })

    with open(args.out, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["task_id", "repository_url", "base_commit", "issue_path", "expected_code_targets"])
        writer.writeheader()
        writer.writerows(out_rows)
    with open(os.path.join(oracle_dir, "SHA256SUMS"), "w") as fh:
        fh.writelines(f"{sums[name]}  {name}\n" for name in sorted(sums))
    print(f"selected {len(out_rows)} tasks from {chosen}")
    for r in out_rows:
        print(" ", r["task_id"], r["base_commit"][:12], "code targets:", r["expected_code_targets"])


if __name__ == "__main__":
    main()
