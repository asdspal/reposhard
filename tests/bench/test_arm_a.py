"""Acceptance test for Arm A: scripted grep and read baseline on the issue text (M6.2)."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "deps_fixture"


def run_extract(issue_path, repo, out_path):
    return subprocess.run(
        [sys.executable, str(ROOT / "bench" / "extract_terms.py"),
         "--issue", str(issue_path), "--repo", str(repo), "--out", str(out_path)],
        capture_output=True, text=True, check=False)


def run_arm_a(issue_path, terms_path, repo, out_path):
    return subprocess.run(
        [sys.executable, str(ROOT / "bench" / "arm_a.py"),
         "--issue", str(issue_path), "--terms", str(terms_path),
         "--repo", str(repo), "--out", str(out_path)],
        capture_output=True, text=True, check=False)


def test_arm_a_finds_importers_and_tests_on_deps_fixture(tmp_path):
    """On deps_fixture with terms for pkg.b, Arm A finds importers pkg/a.py and pkg/e.py
    plus tests/test_a.py, whose test rows come from the whole-word grep (the test file
    is found even where a call form does not import pkg.b directly), within budgets."""
    issue = tmp_path / "issue.txt"
    issue.write_text("The function f in pkg.b and the methods of K, m and n, misbehave.\n")
    terms = tmp_path / "terms.json"
    proc = run_extract(issue, FIXTURE, terms)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(terms.read_text())
    assert "pkg.b" in data["modules"]
    assert {"f", "K", "m", "n"} <= set(data["modules"]["pkg.b"]["symbols"])
    assert data["sha256"]

    out = tmp_path / "arm_a.json"
    proc = run_arm_a(issue, terms, FIXTURE, out)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    assert set(report["importers"]) == {"pkg/a.py", "pkg/c.py", "tests/test_a.py"}
    assert "tests/test_a.py" in report["test_files"]
    # the whole-word grep stage found the test file independently of its import lines
    assert "tests/test_a.py" in report["provenance"]["test_grep_hits"]
    assert report["invocations"] <= 42
    assert report["bytes"] <= 65536
    assert report["tokens"] <= 8192
    assert report["wall_seconds"] <= 60
    for key in ("invocations", "bytes", "tokens", "wall_seconds"):
        assert key in report["budgets"]


def test_invocation_counter_stops_at_42(tmp_path):
    """A repository whose candidate count would exceed the budget is cut at 42 invocations."""
    repo = tmp_path / "big"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "b.py").write_text("def f(x):\n    return x\n")
    # many test files each naming f so every read is one more invocation
    (repo / "tests").mkdir()
    for i in range(60):
        (repo / "tests" / f"test_{i:02d}.py").write_text(f"def test_f{i}():\n    f()\n")
    issue = tmp_path / "issue.txt"
    issue.write_text("pkg.b f is broken\n")
    terms = tmp_path / "terms.json"
    assert run_extract(issue, repo, terms).returncode == 0
    out = tmp_path / "arm_a.json"
    proc = run_arm_a(issue, terms, repo, out)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    assert report["invocations"] == 42
    assert report["budget_stopped"] is True
