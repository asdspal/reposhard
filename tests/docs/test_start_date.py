"""M5.5/R-027: the first commit is on or after 2026-11-11."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def test_check_start_date_script_passes():
    script = ROOT / "scripts" / "check_start_date.sh"
    assert script.exists(), "scripts/check_start_date.sh does not exist"
    proc = subprocess.run(["sh", str(script)], capture_output=True, text=True, cwd=str(ROOT), check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
