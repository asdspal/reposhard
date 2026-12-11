"""Acceptance test for bench/recall_r020.py: parser recall for truth triples (M6.6)."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "bench" / "reports" / "recall_R020_results.txt"


def test_scan_does_not_import_tool_code():
    """The independent scan reads the source only; it never imports RepoShard."""
    src = (ROOT / "bench" / "recall_r020.py").read_text()
    assert not re.search(r"^\s*(import|from)\s+reposhard", src, re.MULTILINE), "recall scan imports tool code"


def test_recall_reported_for_caller_and_test_separately(tmp_path):
    out = tmp_path / "recall.txt"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "bench" / "recall_r020.py"),
         "--repo", "/tmp/requests-76dfda3",
         "--labels", str(ROOT / "bench" / "labels" / "change_tasks.csv"),
         "--out", str(out)],
        capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    text = out.read_text()
    caller = re.search(r"caller recall:\s*(\d+)/(\d+)\s*=\s*([0-9.]+)", text)
    testm = re.search(r"test recall:\s*(\d+)/(\d+)\s*=\s*([0-9.]+)", text)
    assert caller, text
    assert testm, text
    for match in (caller, testm):
        found, total, ratio = int(match[1]), int(match[2]), float(match[3])
        assert 0 <= found <= total
        assert total > 0
        assert abs(ratio - found / total) < 0.001
    # per-task rows exist for the two labelled symbols
    assert "consume_socket_content" in text
    assert "Server" in text
