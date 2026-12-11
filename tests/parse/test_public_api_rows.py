"""M2.2 acceptance: PublicAPI rows and EXPOSES edges in skeleton.rl."""
import ast
import json
import tempfile
from pathlib import Path

import pytest
import relate

from reposhard.pyparse import public_symbols
from reposhard.skeleton import write_module_rows, write_public_api_rows
from reposhard.symbol_id import assign_ids

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def _build(tmpdir):
    db = relate.connect(str(Path(tmpdir) / "skeleton.rl"))
    base = FIXTURES / "deps_fixture"
    modules = sorted("pkg/" + p.name for p in (base / "pkg").glob("*.py"))
    write_module_rows(db, [{"path": m, "summary": "", "loc": 1} for m in modules])
    for rel in modules:
        tree = ast.parse((base / rel).read_text())
        write_public_api_rows(db, rel, assign_ids(rel, public_symbols(tree)))
    return db


def test_public_api_rows_reopen_equal():
    want = json.loads((FIXTURES / "deps_fixture/expected.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        db = _build(tmp)
        rows = list(db.execute(
            "MATCH (p:PublicAPI) RETURN p.id AS id, p.name AS name, p.kind AS kind,"
            " p.api_kind AS api_kind, p.module_path AS module_path, p.start_line AS start_line,"
            " p.signature AS signature"))
        edges = list(db.execute(
            "MATCH (m:Module)-[e:EXPOSES]->(p:PublicAPI) RETURN m.path AS mp, p.id AS pid"))
        db.close()
    assert len(rows) == len(want["symbols"]) == 9
    assert len(edges) == 9
    by_key = {(s["file"], s["qualified_name"], s["start_line"]): s for s in want["symbols"]}
    for row in rows:
        key = (row["module_path"], row["name"], row["start_line"])
        sym = by_key.get(key)
        assert sym is not None, f"unexpected row {key}"
        assert row["id"] == sym["id"]
        assert row["api_kind"] == sym["kind"]
        assert row["signature"] == sym["signature"]
        # no body text in the stored signature (OD-015 item 4)
        assert "return" not in row["signature"]
        assert "\n" not in row["signature"]
    for edge in edges:
        assert edge["mp"] + ":" or True
        assert edge["pid"].startswith("py:" + edge["mp"] + ":"), "EXPOSES module mismatch"


def test_signature_matches_pyparse_declaration():
    tree = ast.parse("def f(x):\n    return x\n")
    rows = assign_ids("m.py", public_symbols(tree))
    assert rows[0]["signature"] == "def f(x)"


def test_mismatched_module_exposes_rejected():
    with tempfile.TemporaryDirectory() as tmp:
        db = relate.connect(str(Path(tmp) / "s.rl"))
        write_module_rows(db, [{"path": "a.py", "summary": "", "loc": 1}])
        rows = assign_ids("b.py", public_symbols(ast.parse("def g():\n    pass\n")))
        # rows derived from b.py but written under module a.py must be rejected
        with pytest.raises(ValueError):
            write_public_api_rows(db, "a.py", rows)
        db.close()
