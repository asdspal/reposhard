"""Acceptance test for labelled change tasks, R-020 precision and recall (M6.5)."""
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


def run_select(repo, out, extra=None):
    cmd = [sys.executable, str(ROOT / "bench" / "select_change_tasks.py"),
           "--repo", str(repo), "--out", str(out),
           "--evidence", str(out) + ".evidence"]
    if extra:
        cmd += extra
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def test_selection_rule_on_deps_fixture(tmp_path):
    """pkg/b.py:f qualifies (direct caller + direct test); K.n does not, because its only
    test is reachable through K.m at depth 2 — a depth-2 caller or test enters neither
    the truth nor the predicted set. Population 1 < 30 records ADVERSE without shrinking."""
    repo = git_repo_of_fixture(tmp_path)
    out = tmp_path / "selection.json"
    proc = run_select(repo, out)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(out.read_text())
    qualifying = data["qualifying"]
    assert any(":f:" in q or q.endswith(":f") or "b.py:f" in q for q in qualifying), qualifying
    assert not any("K.n" in q for q in qualifying)
    assert not any(q.endswith(":K") or ":K:" in q for q in qualifying)
    assert data["population"] == len(qualifying)
    assert data["population"] < 30
    assert data["disposition"] == "ADVERSE"
    assert data["sample_shrunk"] is False
    # the ADVERSE line went through scripts/disposition.py into the evidence file
    evidence = (tmp_path / "selection.json.evidence").read_text()
    assert "DISPOSITION" in evidence and "ADVERSE" in evidence


def test_adverse_branch_on_29_symbols(tmp_path):
    """A 29-symbol scan fixture records ADVERSE with the population size and does not shrink."""
    repo = git_repo_of_fixture(tmp_path)
    scan = tmp_path / "scan.json"
    scan.write_text(json.dumps({"qualifying": [f"py:pkg/x{i}.py:f{i}:function:0000000{i}"
                                               for i in range(29)]}))
    out = tmp_path / "selection.json"
    proc = run_select(repo, out, extra=["--scan-fixture", str(scan)])
    assert proc.returncode == 0, proc.stderr
    data = json.loads(out.read_text())
    assert data["population"] == 29
    assert data["disposition"] == "ADVERSE"
    assert len(data["selected"]) == 0  # the sample is not shrunk to 29; the run is skipped


def test_metric_formulas_hand_example(tmp_path):
    """TP/FP/FN, per-task precision/recall, micro totals, undefined precision counted."""
    sys.path.insert(0, str(ROOT / "bench"))
    import score_change_tasks as sct

    truth = {
        "task1": [("caller", "a.py", 10), ("test", "test_a.py", 20)],
        "task2": [("caller", "c.py", 1)],
    }
    predicted = {
        "task1": [("caller", "a.py", 10), ("caller", "b.py", 5)],
        "task2": [],
    }
    report = sct.score(truth, predicted)
    rows = {r["task"]: r for r in report["per_task"]}
    assert rows["task1"]["tp"] == 1 and rows["task1"]["fp"] == 1 and rows["task1"]["fn"] == 1
    assert rows["task1"]["precision"] == 0.5
    assert rows["task1"]["recall"] == 0.5
    assert rows["task2"]["tp"] == 0 and rows["task2"]["fp"] == 0 and rows["task2"]["fn"] == 1
    assert rows["task2"]["precision"] is None  # undefined, counted, not zeroed
    assert rows["task2"]["recall"] == 0.0
    assert report["undefined_precision_count"] == 1
    assert report["micro"]["tp"] == 1 and report["micro"]["fp"] == 1 and report["micro"]["fn"] == 2
    assert abs(report["micro"]["precision"] - 0.5) < 1e-9
    assert abs(report["micro"]["recall"] - 1 / 3) < 1e-9


def test_exact_match_required(tmp_path):
    """A triple differing only in the line number is not a match."""
    sys.path.insert(0, str(ROOT / "bench"))
    import score_change_tasks as sct

    report = sct.score({"t": [("caller", "a.py", 10)]}, {"t": [("caller", "a.py", 11)]})
    row = report["per_task"][0]
    assert row["tp"] == 0 and row["fp"] == 1 and row["fn"] == 1
