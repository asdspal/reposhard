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
