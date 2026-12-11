"""M5.9/R-015/R-010: damaged clones are rejected; the intact clone passes."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def test_final_gate():
    if os.environ.get("REPOSHARD_CLEAN_CLONE_DEPTH") == "1":
        # inside the gate's own child run the gate is never re-run (OD-011 item 4)
        return
    runner = ROOT / "scripts" / "final_gate.py"
    assert runner.exists(), "scripts/final_gate.py does not exist"
    proc = subprocess.run(
        [sys.executable, str(runner)], capture_output=True, text=True, check=False)
    out = proc.stdout + proc.stderr
    assert "no_current_generation" in out, out[-2000:]
    assert "shard_tampered" in out, out[-2000:]
    assert "INTACT_PASS" in out, out[-2000:]
    assert proc.returncode == 0, out[-2000:]
