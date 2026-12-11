"""M2.4 acceptance: from-import precedence and IMPORTS rows."""
import ast
import json
from pathlib import Path

from reposhard.deps import extract_imports
from reposhard.names import bind_from_import, repo_module_files

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def _files(base):
    return repo_module_files(str(base))


def test_precedence_fixture_bindings():
    base = FIXTURES / "precedence"
    files = _files(base)

    def bind(module, name):
        return bind_from_import(files, module, name)

    # ported from 1_blueprint/spikes/name_resolution_precedence_check.py (S-19, RESULT PASS)
    assert bind("pkg", "tool") == ("submodule", "pkg/tool.py")
    assert bind("pkg", "other") == ("definition", ("pkg/__init__.py", 5))
    assert bind("pkg", "nothing") == ("unresolved_import", None)
    assert bind("pkg", "dup") == ("ambiguous_import", ["pkg/dup.py", "pkg/dup/__init__.py"])
    assert bind("pkg", "twice") == ("ambiguous_import", ["pkg/__init__.py:9", "pkg/__init__.py:13"])
    assert bind("os", "path") == ("external_import", None)
    assert bind("pkg.core", "run") == ("definition", ("pkg/core.py", 1))


def test_deps_fixture_import_rows():
    base = FIXTURES / "deps_fixture"
    files = _files(base)
    want = json.loads((base / "expected.json").read_text())["imports"]
    got = []
    unresolved = []
    # iterate the seven fixture sources (not fixture_check.py, the copied tool);
    # the resolution index covers the whole tree
    import json as _json
    fixture_files = _json.loads((base / "expected.json").read_text())["files"]
    for rel in sorted(fixture_files):
        full = base / rel
        tree = ast.parse(full.read_text())
        rows, unres = extract_imports(rel, tree, files, str(full))
        got.extend(rows)
        unresolved.extend(unres)
    assert len(got) == len(want) == 8, f"got {len(got)} import rows: {got}"
    for row, w in zip(sorted(got, key=lambda r: (r["importer"], r["line"], r["column"])),
                      sorted(want, key=lambda r: (r["importer"], r["line"], r["column"]))):
        assert row["importer"] == w["importer"]
        assert row["imported"] == w["imported"]
        assert row["line"] == w["line"]
        assert row["column"] == w["column"]
        assert row["statement"] == w["statement"]
    ext = [u for u in unresolved if u["reason"] == "external_import"]
    assert len(ext) == 3
    assert {u["text"] for u in ext} == {"import os", "import json", "import requests"}


def test_relative_import_resolution():
    base = FIXTURES / "deps_fixture"
    files = _files(base)
    full = base / "pkg/a.py"
    tree = ast.parse(full.read_text())
    rows, _ = extract_imports("pkg/a.py", tree, files, str(full))
    by_stmt = {r["statement"]: r["imported"] for r in rows}
    assert by_stmt["from .b import f as g, f"] == "pkg/b.py"
    assert by_stmt["from .c import h"] == "pkg/c.py"
