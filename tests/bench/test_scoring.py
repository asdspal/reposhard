"""Acceptance test for bench/score.py: expected-target recall, success, bytes, tokens (M6.4)."""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ORACLE = ROOT / "bench" / "oracle"


def run_score(args, cwd=None):
    return subprocess.run([sys.executable, str(ROOT / "bench" / "score.py")] + args,
                          capture_output=True, text=True, check=False, cwd=cwd)


def write_results(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def make_oracle_copy(tmp_path, tamper=False):
    dest = tmp_path / "oracle"
    shutil.copytree(ORACLE, dest, ignore=shutil.ignore_patterns("data", "SOURCE.md"))
    if tamper:
        victim = min(dest.glob("astropy__astropy-*.json"))
        data = json.loads(victim.read_text())
        data["expected_source_files"].append({"kind": "code", "path": "tampered.py"})
        victim.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    return dest


def hand_rows(task_ids):
    """Three hand rows: full coverage, one missing target, one non_code-only extra."""
    tid = task_ids[0]
    return [
        {"task_id": tid, "arm": "A", "output_text": "astropy/modeling/separable.py\n",
         "targets_found": ["astropy/modeling/separable.py"]},
        {"task_id": tid, "arm": "B", "output_text": "nothing relevant\n",
         "targets_found": []},
    ]


def test_oracle_hash_check_passes_on_real_oracle(tmp_path):
    rows = tmp_path / "results.jsonl"
    write_results(rows, hand_rows(["astropy__astropy-12907"]))
    out = tmp_path / "report.json"
    proc = run_score(["--oracle-dir", str(ORACLE), "--results", str(rows), "--out", str(out)])
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    assert report["oracle_hash_check"] == "pass"
    assert report["encoding_sha256"] == "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
    assert report["encoding_hash_check"] == "pass"


def test_tampered_oracle_is_refused(tmp_path):
    oracle = make_oracle_copy(tmp_path, tamper=True)
    rows = tmp_path / "results.jsonl"
    write_results(rows, hand_rows(["astropy__astropy-12907"]))
    proc = run_score(["--oracle-dir", str(oracle), "--results", str(rows),
                      "--out", str(tmp_path / "report.json")])
    assert proc.returncode != 0
    assert "oracle" in (proc.stderr + proc.stdout).lower()
    assert not (tmp_path / "report.json").exists()


def test_hand_example_scores(tmp_path):
    """One success, one missing_target failure, one non_code target in its own column."""
    oracle = tmp_path / "oracle"
    oracle.mkdir()
    task = {
        "task_id": "hand__task-1",
        "base_commit": "0" * 40,
        "expected_source_files": [
            {"kind": "code", "path": "src/mod.py"},
            {"kind": "non_code", "path": "docs/mod.rst"},
        ],
        "expected_test_files": [{"kind": "test", "path": "tests/test_mod.py"}],
    }
    payload = json.dumps(task, indent=2, sort_keys=True) + "\n"
    (oracle / "hand__task-1.json").write_text(payload)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    (oracle / "SHA256SUMS").write_text(f"{digest}  hand__task-1.json\n")
    rows = tmp_path / "results.jsonl"
    write_results(rows, [
        {"task_id": "hand__task-1", "arm": "A", "output_text": "src/mod.py\n",
         "targets_found": ["src/mod.py"]},
        {"task_id": "hand__task-1", "arm": "B", "output_text": "no hits\n",
         "targets_found": []},
    ])
    out = tmp_path / "report.json"
    proc = run_score(["--oracle-dir", str(oracle), "--results", str(rows), "--out", str(out)])
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    by_arm = {r["arm"]: r for r in report["rows"]}
    assert by_arm["A"]["success"] is True
    assert by_arm["A"]["non_code_targets"] == 1
    assert by_arm["B"]["success"] is False
    assert by_arm["B"]["failure_reason"] == "missing_target"
    assert by_arm["B"]["missing"] == ["src/mod.py"]
    assert by_arm["A"]["bytes"] == len(b"src/mod.py\n")
    assert by_arm["A"]["tokens"] > 0
    assert report["successes"] == 1
    assert report["failures"]["missing_target"] == 1


def test_budget_exhausted_reason_when_arm_stopped_on_a_budget(tmp_path):
    """17.2: failures are reported by reason — an arm the budget stopped with
    missing targets is budget_exhausted, not missing_target."""
    rows = tmp_path / "results.jsonl"
    tid = "astropy__astropy-12907"
    write_results(rows, [
        {"task_id": tid, "arm": "A", "output_text": "nothing\n",
         "targets_found": [], "budget_exhausted": True},
        {"task_id": tid, "arm": "B", "output_text": "nothing\n",
         "targets_found": []},
    ])
    out = tmp_path / "report.json"
    proc = run_score(["--oracle-dir", str(ORACLE), "--results", str(rows), "--out", str(out)])
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    reasons = {(r["task_id"], r["arm"]): r["failure_reason"] for r in report["rows"]}
    assert reasons[(tid, "A")] == "budget_exhausted", reasons
    assert reasons[(tid, "B")] == "missing_target", reasons
    # a successful row never carries a failure reason even when the budget stopped it
    rows2 = tmp_path / "results2.jsonl"
    write_results(rows2, [
        {"task_id": tid, "arm": "A", "output_text": "astropy/modeling/separable.py\n",
         "targets_found": ["astropy/modeling/separable.py"], "budget_exhausted": True},
    ])
    out2 = tmp_path / "report2.json"
    proc = run_score(["--oracle-dir", str(ORACLE), "--results", str(rows2), "--out", str(out2)])
    report2 = json.loads(out2.read_text())
    row = next(r for r in report2["rows"] if r["arm"] == "A")
    assert row["success"] is True
    assert row["failure_reason"] is None
