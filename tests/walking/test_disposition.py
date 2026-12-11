"""Acceptance test for the disposition helper (moved to M0.8, OD-012 item 13).

BLOCKED, ADVERSE and UNRESOLVED write their DISPOSITION line and exit 0 so the
gate reads the recorded state; FAIL exits 1; an unknown state is refused.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT = ROOT / "scripts" / "disposition.py"


def run(tmp_path, *args):
    evidence = tmp_path / "ev.txt"
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), str(evidence)] + list(args),
        check=False,
        capture_output=True,
        text=True,
    )
    body = evidence.read_text() if evidence.exists() else ""
    return proc, body


def test_blocked_writes_line_and_exits_zero(tmp_path):
    proc, body = run(tmp_path, "M0.8", "BLOCKED", "no cli found")
    assert proc.returncode == 0
    assert "DISPOSITION M0.8 BLOCKED: no cli found" in body


def test_adverse_and_unresolved_exit_zero(tmp_path):
    for state in ("ADVERSE", "UNRESOLVED"):
        proc, body = run(tmp_path, "M9.9", state, "detail text")
        assert proc.returncode == 0, state
        assert "DISPOSITION M9.9 {}: detail text".format(state) in body


def test_fail_exits_one(tmp_path):
    proc, body = run(tmp_path, "M0.8", "FAIL", "broke")
    assert proc.returncode == 1
    assert "DISPOSITION M0.8 FAIL: broke" in body


def test_pass_exits_zero(tmp_path):
    proc, body = run(tmp_path, "M0.8", "PASS", "fine")
    assert proc.returncode == 0
    assert "DISPOSITION M0.8 PASS: fine" in body


def test_unknown_state_refused(tmp_path):
    proc, body = run(tmp_path, "M0.8", "MAYBE", "x")
    assert proc.returncode != 0
    assert "DISPOSITION" not in body
