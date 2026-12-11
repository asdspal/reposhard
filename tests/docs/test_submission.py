"""M5.4/R-013/R-028/R-029: submission checklist, license, AI-use statement."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SUBMISSION = ROOT / "SUBMISSION.md"


def read():
    assert SUBMISSION.exists(), "SUBMISSION.md does not exist"
    return SUBMISSION.read_text()


def test_license_file_at_root():
    assert (ROOT / "LICENSE").exists(), "LICENSE missing"
    text = (ROOT / "LICENSE").read_text()
    assert "MIT" in text or "mit" in text


def test_checklist_items_present():
    text = read().lower()
    for item in (
        "start date",
        "first commit",
        "reused",
        "ai coding tool",
        "third-party",
        "public",
        "license",
        "demo video",
        "relate",
    ):
        assert item in text, item


def test_topic_item_names_relate():
    text = read().lower()
    assert "topic" in text
    assert "relate" in text


def test_clone_url_consistent():
    repo = json.loads((ROOT / "repo.json").read_text())
    url = repo["public_clone_url"]
    assert url.startswith("https://github.com/")
    assert "reposhard" in url
    assert url in read(), "SUBMISSION.md must quote the same clone URL"


def test_manual_checks_recorded_as_manual():
    text = read().lower()
    assert "manual" in text


def test_t024_line_matches_recorded_disposition():
    """M7.7 exit gate: one T-024 line carrying the R-024 disposition."""
    text = read()
    lines = [line for line in text.splitlines() if "T-024" in line]
    assert len(lines) == 1, f"expected exactly one T-024 line, got {len(lines)}"
    line = lines[0]
    if line.startswith("R-024 PASS") or "R-024 PASS" in line:
        assert "plan/evidence/M7.4.txt" in line
    elif "R-024 BLOCKED" in line:
        assert any(f"plan/evidence/{name}" in line
                   for name in ("M0.8.txt", "M7.1.txt", "M7.2.txt", "M7.3.txt"))
    elif "R-024 FAIL" in line:
        assert "plan/evidence/M7.4.txt" in line
        assert "escalat" in text.lower(), "a FAIL disposition needs an escalation line"
        assert "R-024 PASS" not in line
    else:
        raise AssertionError(f"the T-024 line carries no R-024 disposition: {line}")


def test_t026_line_cites_m76():
    text = read()
    lines = [line for line in text.splitlines() if "T-026" in line]
    assert len(lines) == 1, f"expected exactly one T-026 line, got {len(lines)}"
    line = lines[0]
    assert line.startswith(("R-026 PASS", "R-026 FAIL")) or \
        "R-026 PASS" in line or "R-026 FAIL" in line, line
    assert "plan/evidence/M7.6.txt" in line
