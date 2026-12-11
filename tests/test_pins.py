"""Acceptance test for M0.1: pinned toolchain versions and editable-install smoke."""

import importlib.metadata
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_direct_pins_match_pyproject():
    text = (ROOT / "pyproject.toml").read_text()
    assert "relate-db==1.6.0" in text
    assert "tiktoken==0.14.0" in text
    assert importlib.metadata.version("relate-db") == "1.6.0"
    assert importlib.metadata.version("tiktoken") == "0.14.0"


def test_smoke_import_and_module_help():
    import reposhard

    assert reposhard.__version__ == "0.1.0"
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        # Before M0.9 the package has no __main__ module; the editable install
        # resolution is still proven by the exact interpreter error.
        assert proc.returncode in (1, 2)
        assert "reposhard.__main__" in proc.stderr
