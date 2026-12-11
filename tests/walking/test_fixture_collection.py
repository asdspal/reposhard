"""Acceptance test (OD-015 item 1): pytest never collects tests/fixtures.

The copied upstream fixture test modules live under tests/fixtures; the
recursive gate must never collect them.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def test_fixtures_never_collected():
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests", "--collect-only", "-q"],
        check=False,
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    lines = proc.stdout.splitlines()
    fixture_items = [l for l in lines if "tests/fixtures" in l and "::" in l]
    assert not fixture_items, fixture_items
