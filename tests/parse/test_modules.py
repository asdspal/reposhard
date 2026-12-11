"""M2.1 acceptance: module discovery rows (path, summary, loc)."""
from pathlib import Path

from reposhard.skeleton import discover_modules

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def test_tiny_module_rows():
    rows = discover_modules(str(FIXTURES / "tiny"))
    paths = [r["path"] for r in rows]
    assert paths == ["pkg/__init__.py", "pkg/mod.py"]
    by_path = {r["path"]: r for r in rows}
    # blueprint 7.1: docstring first line + " " + public top-level names
    assert by_path["pkg/mod.py"]["summary"] == "Tiny fixture module. public_function"
    assert by_path["pkg/__init__.py"]["summary"] == " "
    with open(FIXTURES / "tiny/pkg/mod.py") as fh:
        assert by_path["pkg/mod.py"]["loc"] == sum(1 for line in fh if line.strip())


def test_deps_fixture_excludes_test_files():
    rows = discover_modules(str(FIXTURES / "deps_fixture"))
    paths = [r["path"] for r in rows]
    assert "tests/test_a.py" not in paths
    # fixture_check.py is the copied verification tool kept in the fixture tree
    # for the M2.6 manual check; it is a real non-test module, so discovery
    # includes it. The seven fixture sources match expected.json minus tests.
    assert paths == [
        "fixture_check.py",
        "pkg/__init__.py", "pkg/a.py", "pkg/b.py", "pkg/c.py", "pkg/d.py", "pkg/e.py"
    ]
    for row in rows:
        assert len(row["summary"]) <= 160
        assert row["loc"] >= 0


def test_summary_first_docstring_line_cut_to_160(tmp_path):
    long_line = "x" * 200
    (tmp_path / "mod.py").write_text(f'"""{long_line}\nsecond line."""\n\n\ndef f():\n    pass\n')
    rows = discover_modules(str(tmp_path))
    assert rows[0]["summary"] == "x" * 160
    assert rows[0]["path"] == "mod.py"
