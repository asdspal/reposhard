"""Acceptance test for bench/run_benchmark.py on the two-task fixture (M6.12, R-018)."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TWO_TASK = ROOT / "tests" / "bench" / "fixtures" / "two_task.csv"


def build_fixture_repo(tmp_path):
    """A small python repository with two commits; returns (repo_path, commit1, commit2)."""
    repo = tmp_path / "fixture_repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "mod.py").write_text('"""Mod."""\n\n\ndef alpha(x):\n    return x\n')
    (repo / "pkg" / "user.py").write_text('"""User."""\n\n\nimport pkg.mod\n\n\ndef use():\n    return pkg.mod.alpha(1)\n')
    (repo / "tests").mkdir()
    (repo / "tests" / "test_mod.py").write_text(
        "from pkg.mod import alpha\n\n\ndef test_alpha():\n    assert alpha(1) == 1\n")
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    for cmd in (["git", "init", "-q", str(repo)], ["git", "-C", str(repo), "add", "-A"],
                ["git", "-C", str(repo), "commit", "-qm", "c1"]):
        subprocess.run(cmd, check=True, env=env, capture_output=True)
    c1 = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                        capture_output=True, text=True, check=True).stdout.strip()
    (repo / "pkg" / "mod.py").write_text(
        '"""Mod."""\n\n\ndef alpha(x):\n    return x\n\n\ndef beta():\n    return alpha(1)\n')
    for cmd in (["git", "-C", str(repo), "add", "-A"],
                ["git", "-C", str(repo), "commit", "-qm", "c2"]):
        subprocess.run(cmd, check=True, env=env, capture_output=True)
    c2 = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                        capture_output=True, text=True, check=True).stdout.strip()
    return str(repo), c1, c2


def write_benchmark_inputs(tmp_path, repo, c1, c2):
    """Write tasks csv, oracle dir, issues for the two fixture tasks."""
    benchdir = tmp_path / "benchrun"
    oracle = benchdir / "oracle"
    issues = benchdir / "issues"
    oracle.mkdir(parents=True)
    issues.mkdir()
    rows = []
    for tid, commit in (("fx-1", c1), ("fx-2", c2)):
        (issues / f"{tid}.txt").write_text(f"alpha in pkg.mod misbehaves for {tid}\n")
        doc = {
            "base_commit": commit,
            "expected_source_files": [{"kind": "code", "path": "pkg/user.py"}],
            "expected_test_files": [{"kind": "test", "path": "tests/test_mod.py"}],
        }
        (oracle / f"{tid}.json").write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
        rows.append((tid, commit))
    sums = "".join(
        f"{hashlib.sha256((oracle / f'{tid}.json').read_bytes()).hexdigest()}  {tid}.json\n"
        for tid, _ in rows)
    (oracle / "SHA256SUMS").write_text(sums)
    template = TWO_TASK.read_text()
    csv_text = template.replace("FIXTURE_REPO", repo).replace("BASE_COMMIT_1", c1).replace(
        "BASE_COMMIT_2", c2)
    tasks = benchdir / "tasks.csv"
    tasks.write_text(csv_text)
    repo_json = benchdir / "repo.json"
    repo_json.write_text(json.dumps({"repository_url": repo, "pinned_commit": c2}))
    return benchdir, tasks, repo_json


def run_benchmark(benchdir, tasks, repo_json, extra=()):
    return subprocess.run(
        [sys.executable, str(ROOT / "bench" / "run_benchmark.py"),
         "--benchmark-repo-json", str(repo_json), "--tasks", str(tasks),
         "--oracle-dir", str(benchdir / "oracle"), "--issues-dir", str(benchdir / "issues"),
         "--gens-dir", str(benchdir / "gens"), "--out", str(benchdir / "reports"),
         "--skip-disposition-check"] + list(extra),
        capture_output=True, text=True, check=False)


def test_benchmark_two_tasks(tmp_path):
    repo, c1, c2 = build_fixture_repo(tmp_path)
    benchdir, tasks, repo_json = write_benchmark_inputs(tmp_path, repo, c1, c2)
    proc = run_benchmark(benchdir, tasks, repo_json)
    assert proc.returncode == 0, proc.stderr
    report = json.loads((benchdir / "reports" / "benchmark.json").read_text())
    assert report["task_count"] == 2
    # the sha256 of the tasks csv is recorded
    assert report["tasks_csv_sha256"] == hashlib.sha256(tasks.read_bytes()).hexdigest()
    commits = {"fx-1": c1, "fx-2": c2}
    for row in report["rows"]:
        assert row["base_commit"] == commits[row["task_id"]]
        # generation source_commit equals base_commit (OD-007 item 7)
        assert row["generation_source_commit"] == row["base_commit"]
        assert row["generation_id8"]
        assert row["oracle_sha256"] == hashlib.sha256(
            (benchdir / "oracle" / f"{row['task_id']}.json").read_bytes()).hexdigest()
        # index setup time reported separately (OD-010 item 8)
        assert "index_setup_seconds" in row
        for arm in ("arm_a", "arm_b"):
            assert arm in row
            budgets = row[arm]["budgets"]
            assert budgets["invocations"] == 42
            assert budgets["bytes"] == 65536
            assert budgets["tokens"] == 8192
            assert budgets["wall_seconds"] == 60
            assert "success" in row[arm]
    # oracle hash check ran before scoring
    assert report["oracle_hash_check"] == "pass"
    # both arms measured on every row: the fixture oracle target is pkg/mod.py
    succ_a = [r for r in report["rows"] if r["arm_a"]["success"]]
    assert succ_a, "arm A should find pkg/user.py on at least one fixture task"


def test_tampered_oracle_refused(tmp_path):
    repo, c1, c2 = build_fixture_repo(tmp_path)
    benchdir, tasks, repo_json = write_benchmark_inputs(tmp_path, repo, c1, c2)
    tampered = json.loads((benchdir / "oracle" / "fx-1.json").read_text())
    tampered["expected_source_files"] = []
    (benchdir / "oracle" / "fx-1.json").write_text(json.dumps(tampered))
    proc = run_benchmark(benchdir, tasks, repo_json)
    assert proc.returncode != 0
    assert "oracle" in (proc.stdout + proc.stderr).lower()
