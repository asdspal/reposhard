"""Acceptance test for bench/measure.py: time, peak memory, shard bytes, compression (M6.8)."""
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


def run_measure(repo, out):
    return subprocess.run(
        [sys.executable, str(ROOT / "bench" / "measure.py"), "--repo", str(repo), "--out", str(out)],
        capture_output=True, text=True, check=False)


def test_measurement_fields_and_labels(tmp_path):
    repo = git_repo_of_fixture(tmp_path)
    out = tmp_path / "measure.json"
    proc = run_measure(repo, out)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    for key in ("index_time_seconds_median", "peak_rss_bytes", "source_bytes",
                "three_shard_bytes", "combined_bytes", "manifest_bytes",
                "shard_to_source_ratio", "space_saving_combined",
                "three_shard_excess", "counts"):
        assert key in report, key
    # index time is the median of three runs
    assert len(report["index_time_seconds_runs"]) == 3
    assert report["index_time_seconds_median"] == sorted(report["index_time_seconds_runs"])[1]
    # peak RSS sums parent and worker in the same sampling pass, never ru_maxrss alone
    assert report["peak_rss_method"] == "proc_status_vmrss_sum_per_pass"
    assert report["peak_rss_bytes"] > 0
    # layout consistency: percentages COMPUTED from this run's measured bytes
    comb = report["combined_bytes"]
    three = report["three_shard_bytes"]
    assert comb > 0 and three > 0
    want_saving = round((1 - comb / three) * 100, 1)
    want_excess = round((three / comb - 1) * 100, 1)
    assert report["space_saving_combined"] == want_saving
    assert report["three_shard_excess"] == want_excess
    # the labelled baselines are printed and compared, never used as inputs
    assert report["baseline_combined_bytes"] == 753664
    assert report["baseline_three_shard_bytes"] == 815104
    assert "baseline_comparison" in report
    # every figure carries a label
    for entry in report["figures"]:
        assert entry["label"] in ("MEASURED", "COMPUTED", "ESTIMATE"), entry


def test_ratio_threshold_on_real_measurement():
    """The critical threshold (OD-006 item 2): shard_to_source_ratio at most 0.25 on the
    pinned psf/requests measurement, read from the committed real measurement file."""
    real = ROOT / "bench" / "reports" / "measurement_real.json"
    assert real.exists(), "bench/reports/measurement_real.json missing — run the real measurement"
    report = json.loads(real.read_text())
    assert report["shard_to_source_ratio"] <= 0.25


def test_consistency_assertion_catches_mismatch():
    """The consistency check must fail when written figures do not match the computation."""
    sys.path.insert(0, str(ROOT / "bench"))
    import measure
    try:
        measure.assert_consistent(1000, 500, 49.0, 100.0)
    except AssertionError:
        return
    raise AssertionError("mismatched percentages were not caught")
