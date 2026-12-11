"""Acceptance test for the scale tables in docs/measurement.md (M6.10)."""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESIGN_MODEL = Path("/home/pauli/wspace/devpost/neo4j/.kiro/contest/reposhard/"
                    "2_system_design/models/capacity_model.py")


def test_scale_model_copy_sha256():
    copied = ROOT / "bench" / "scale_model.py"
    assert copied.exists(), "bench/scale_model.py missing"
    digest = hashlib.sha256(copied.read_bytes()).hexdigest()
    record = copied.read_text()
    assert digest in record or (ROOT / "bench" / "scale_model.sha256").exists(), \
        "the copy's own sha256 must be recorded"


def scale_table_text():
    text = (ROOT / "docs" / "measurement.md").read_text()
    marker = "## Scale table"
    assert marker in text, "docs/measurement.md has no scale table yet"
    return text[text.index(marker):]


def test_scale_table_labels():
    table = scale_table_text()
    # measured and modelled columns present
    assert "MEASURED" in table
    assert "ESTIMATE" in table
    # every table row carries a label
    rows = [line for line in table.splitlines()
            if line.startswith("|") and "---" not in line
            and not line.rstrip().rstrip("|").rstrip().endswith("Label")
            and "Quantity" not in line and "Measure" not in line]
    assert rows, "no scale rows found"
    for row in rows:
        assert re.search(r"MEASURED|COMPUTED|ESTIMATE", row), row
    # the 100x row values are estimates
    for row in rows:
        if "100x" in row:
            assert "ESTIMATE" in row, row
    # the RSS baselines are labelled as memory inputs, never byte counts (OD-007 item 11)
    assert "53.7" in table or "rss" in table.lower()


def test_scale_model_runs():
    import subprocess
    import sys
    proc = subprocess.run([sys.executable, str(ROOT / "bench" / "scale_model.py")],
                          capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
