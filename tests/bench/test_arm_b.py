"""Acceptance test for Arm B: orient plus blast-radius calls on the issue text (M6.3)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "deps_fixture"


def git_repo_of_fixture(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE, repo, ignore=shutil.ignore_patterns(
        "expected.json", "evolution_expected.json", "fixture_check*"))
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t",
                  "commit", "-qm", "init"]):
        subprocess.run(["git", "-C", str(repo)] + args, check=True, capture_output=True)
    return repo


def index_repo(repo, out):
    return subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(repo), "--out", str(out)],
        capture_output=True, text=True, check=False)


def extract_terms(issue, repo, out):
    return subprocess.run(
        [sys.executable, str(ROOT / "bench" / "extract_terms.py"),
         "--issue", str(issue), "--repo", str(repo), "--out", str(out)],
        capture_output=True, text=True, check=False)


def run_arm_b(issue, terms, shards, out, extra=None):
    cmd = [sys.executable, str(ROOT / "bench" / "arm_b.py"),
           "--issue", str(issue), "--terms", str(terms),
           "--shards", str(shards), "--out", str(out)]
    if extra:
        cmd += extra
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def make_terms(tmp_path):
    repo = git_repo_of_fixture(tmp_path)
    issue = tmp_path / "issue.txt"
    issue.write_text("The function f in pkg.b and the methods of K, m and n, misbehave.\n")
    terms = tmp_path / "terms.json"
    assert extract_terms(issue, repo, terms).returncode == 0
    shards = tmp_path / "shards"
    proc = index_repo(repo, shards)
    assert proc.returncode == 0, proc.stderr
    return repo, issue, terms, shards


def test_selected_symbols_equal_expected_set(tmp_path):
    """On the deps fixture the selected symbols equal the expected set, within budgets."""
    _repo, issue, terms, shards = make_terms(tmp_path)
    out = tmp_path / "arm_b.json"
    proc = run_arm_b(issue, terms, shards, out)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    assert sorted(report["selected"]) == ["K", "K.m", "K.n", "f"]
    assert report["invalid_selection"] == []
    assert report["invocations"] <= 21
    assert report["bytes"] <= 65536
    assert report["tokens"] <= 8192
    assert report["wall_seconds"] <= 60
    # the blast rows are the arm output: import and test rows exist for pkg.b symbols
    assert any(r["relation"] == "test" for r in report["rows"])
    assert any(r["relation"] == "import" for r in report["rows"])


def test_missing_symbol_is_invalid_selection(tmp_path):
    """A shared term absent from the orient response is recorded as invalid_selection."""
    _repo, issue, terms, shards = make_terms(tmp_path)
    data = json.loads(terms.read_text())
    data["modules"]["pkg.b"]["symbols"].append("qzz_missing")
    terms.write_text(json.dumps(data))
    out = tmp_path / "arm_b.json"
    proc = run_arm_b(issue, terms, shards, out)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    assert "qzz_missing" in report["invalid_selection"]


def test_byte_budget_stops_arm_b(tmp_path):
    """The byte/token/time counters stop Arm B at the same limits as Arm A (test seam:
    override fixture only, benchmark runs use the contract defaults)."""
    _repo, issue, terms, shards = make_terms(tmp_path)
    out = tmp_path / "arm_b.json"
    proc = run_arm_b(issue, terms, shards, out,
                     extra=["--budget-override", json.dumps({"bytes": 10})])
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    assert report["budget_stopped"] is True
    assert report["invocations"] <= 2
    assert report["budgets"]["bytes"] == 65536  # the contract default is still reported
