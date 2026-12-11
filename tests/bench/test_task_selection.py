"""M6.1/R-018: the SWE-bench Verified task set and oracle are frozen deterministically."""
import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
EXPECTED_IDS = [
    "astropy__astropy-12907", "astropy__astropy-13033", "astropy__astropy-13236",
    "astropy__astropy-13398", "astropy__astropy-13453", "astropy__astropy-13579",
    "astropy__astropy-13977", "astropy__astropy-14096", "astropy__astropy-14182",
    "astropy__astropy-14309",
]


def run_selection():
    return subprocess.run(
        [sys.executable, str(ROOT / "bench" / "select_tasks.py"),
         "--benchmark-repo-json", str(ROOT / "bench" / "benchmark_repo.json"),
         "--out", str(ROOT / "bench" / "tasks.csv")],
        capture_output=True, text=True, cwd=str(ROOT), check=False)


def rows():
    with open(ROOT / "bench" / "tasks.csv") as fh:
        return list(csv.DictReader(fh))


def test_script_exists():
    assert (ROOT / "bench" / "select_tasks.py").exists(), "bench/select_tasks.py does not exist"


def test_exactly_ten_expected_rows():
    assert [r["task_id"] for r in rows()] == EXPECTED_IDS


def test_stable_across_two_runs():
    import pytest
    if not (ROOT / "bench" / "oracle" / "data" / "swe-bench-verified-test.parquet").exists():
        pytest.skip("the pinned parquet is machine-local (not committed — no license "
                    "statement on the dataset card, OD-014 item 5)")
    first = (ROOT / "bench" / "tasks.csv").read_bytes()
    proc = run_selection()
    assert proc.returncode == 0, proc.stderr[-500:]
    assert (ROOT / "bench" / "tasks.csv").read_bytes() == first


def test_oracle_hashes_match():
    sums = {}
    for line in (ROOT / "bench" / "oracle" / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split(None, 1)
        sums[name.strip()] = digest
    oracle = ROOT / "bench" / "oracle"
    for row in rows():
        path = oracle / (row["task_id"] + ".json")
        assert path.exists(), row["task_id"]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert sums.get(path.name) == digest, path.name


def test_each_task_has_a_code_target():
    for row in rows():
        oracle = json.loads((ROOT / "bench" / "oracle" / (row["task_id"] + ".json")).read_text())
        assert any(e.get("kind") == "code" for e in oracle["expected_source_files"]), row["task_id"]


def test_below_ten_records_adverse(tmp_path):
    """A 9-instance fixture writes ADVERSE and no padded list (OD-012 item 12)."""
    fixture = tmp_path / "nine.json"
    fixture.write_text(json.dumps({"instance_ids": [f"i{i}" for i in range(9)]}))
    proc = subprocess.run(
        [sys.executable, str(ROOT / "bench" / "select_tasks.py"),
         "--fixture-instances", str(fixture), "--out", str(tmp_path / "tasks.csv")],
        capture_output=True, text=True, cwd=str(ROOT), check=False)
    assert proc.returncode == 0
    assert "ADVERSE" in proc.stdout + proc.stderr
    out = tmp_path / "tasks.csv"
    assert not out.exists() or len(out.read_text().splitlines()) <= 1
