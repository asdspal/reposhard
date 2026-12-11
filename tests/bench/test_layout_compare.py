"""Acceptance test for bench/layout_compare.py (M6.11, R-019)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "deps_fixture"


def git_repo(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE, repo, ignore=shutil.ignore_patterns(
        "expected.json", "evolution_expected.json", "fixture_check*"))
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t",
                  "commit", "-qm", "init"]):
        subprocess.run(["git", "-C", str(repo)] + args, check=True, capture_output=True)
    return repo


def run_compare(repo, out):
    return subprocess.run(
        [sys.executable, str(ROOT / "bench" / "layout_compare.py"), str(repo), "--out", str(out)],
        capture_output=True, text=True, check=False)


def test_layout_transport_measured(tmp_path):
    out = tmp_path / "cmp.json"
    proc = run_compare(git_repo(tmp_path), out)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    layout = report["layout"]
    for side in ("combined", "three_shards"):
        for key in ("build_seconds", "open_seconds", "bytes"):
            assert key in layout[side], key
            assert layout[side][key] > 0
    # every number carries MEASURED
    assert report["labels"]["layout"] == "MEASURED"
    assert report["labels"]["transport"] == "MEASURED"
    # the Relate MCP comparison is unresolved (SP-4: no relate serve --mcp CLI pinned)
    assert report["relate_mcp_comparison"] == "unresolved"
    assert "relate serve --mcp" in report["relate_mcp_reason"]
    # no unmeasured performance claim
    text = out.read_text()
    assert "ESTIMATE" not in text or "unresolved" in text


def test_report_has_query_latency(tmp_path):
    out = tmp_path / "cmp.json"
    proc = run_compare(git_repo(tmp_path), out)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    assert "orient_query_ms" in report["layout"]["combined"]
    assert "orient_query_ms" in report["layout"]["three_shards"]
