"""Acceptance test for the 10x fixture measurement (M6.9, R-019)."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_make_10x_fixture_file_count(tmp_path):
    repo = tmp_path / "fx10x"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "bench" / "make_10x_fixture.py"), str(repo)],
        capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    ls = subprocess.run(["git", "-C", str(repo), "ls-files"], capture_output=True,
                        text=True, check=True).stdout.splitlines()
    src = subprocess.run(["git", "-C", "/tmp/requests-76dfda3", "ls-files"],
                         capture_output=True, text=True, check=True).stdout.splitlines()
    assert len(ls) == 10 * len(src), (len(ls), len(src))


def test_measure_10x_no_limit_exceeded(tmp_path):
    repo = tmp_path / "fx10x"
    subprocess.run([sys.executable, str(ROOT / "bench" / "make_10x_fixture.py"), str(repo)],
                   check=True, capture_output=True)
    out = tmp_path / "m10x.json"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "bench" / "measure_10x.py"), "--repo", str(repo),
         "--out", str(out)],
        capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    # the copies are not real history; the report must say so (edge case)
    assert report["fixture_kind"] == "10x_synthetic"
    assert "not real history" in report["caveat"]
    # no limit of blueprint 7.4 is exceeded at 10x
    assert report["limit_check"], "no limit rows recorded"
    for row in report["limit_check"]:
        assert row["status"] == "within", row
    assert report["any_exceeded"] is False
