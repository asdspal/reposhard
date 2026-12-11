"""M5.3/R-012/R-025: the README carries the judge contract and honest limits."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
README = ROOT / "README.md"


def read():
    assert README.exists(), "README.md does not exist"
    return README.read_text()


def test_project_name_and_pitch():
    text = read()
    assert "RepoShard" in text
    assert re.search(r"^#\s+RepoShard", text, re.MULTILINE)


def test_use_case_and_relationships():
    text = read().lower()
    assert "use case" in text
    assert "relationships" in text or "relationship" in text
    for rel in ("CALLS", "IMPORTS", "TESTED_BY", "CO_CHANGED_WITH"):
        assert rel in read()


def test_relate_mode_and_why():
    text = read().lower()
    assert "single file" in text or "single-file" in text
    assert "why" in text


def test_relate_version_matches_toolchain():
    text = read()
    assert "1.6.0" in text, "pin must match plan/toolchain.md (relate-db 1.6.0)"


def test_prerequisites_and_first_result_block():
    text = read()
    assert "Python 3.9" in text
    assert "git" in text.lower()
    assert ".venv/bin/python -m pip install -e ." in text
    # the first-result commands sit in one fenced block under a first-result heading
    m = re.search(r"^#+.*first result.*?\n(.*?)^```(\w*)\n(.*?)^```", text, re.MULTILINE | re.DOTALL | re.IGNORECASE)
    assert m, "no fenced block under a first-result heading"
    block = m.group(3)
    assert "pip install -e ." in block
    assert "reposhard" in block


def test_store_path():
    text = read()
    assert "shards/" in text


def test_honest_limits_and_out_of_scope():
    text = read().lower()
    assert "limit" in text
    assert "out of scope" in text
    assert "multi-language" in text or "multi language" in text
