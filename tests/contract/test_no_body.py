"""M2.9 acceptance: the no-body guard on every extracted string (T-017 shape)."""
import ast
import tempfile
from pathlib import Path

import pytest
import relate

from reposhard.bodyguard import assert_no_body, permitted_declaration
from reposhard.pyparse import public_symbols
from reposhard.skeleton import write_module_rows, write_public_api_rows
from reposhard.symbol_id import assign_ids

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def test_permitted_declaration_exact_header():
    source = "def f(x, y=1):\n    return x + y\n"
    tree = ast.parse(source)
    node = tree.body[0]
    assert permitted_declaration(node) == "def f(x, y=1)"
    klass = ast.parse("class K(Base):\n    pass\n").body[0]
    assert permitted_declaration(klass) == "class K(Base)"


def test_assert_no_body_rejects_markers():
    assert_no_body(["def f(x)", "class K", "innocent summary"])
    for bad in ("def f(x)\n    return x", "line one\nline two", "summary with return x in it",
                "yield value", "raise ValueError", None):
        with pytest.raises(ValueError):
            assert_no_body(["def f(x)", bad])


def test_fixture_signatures_equal_ast_declarations():
    base = FIXTURES / "deps_fixture"
    for path in sorted((base / "pkg").glob("*.py")):
        tree = ast.parse(path.read_text())
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                rows = public_symbols(ast.parse(path.read_text()))
                mine = next((r for r in rows if r["start_line"] == node.lineno), None)
                assert mine is not None
                assert mine["signature"] == permitted_declaration(node)


def test_writer_rejects_body_marker_before_any_row():
    with tempfile.TemporaryDirectory() as tmp:
        db = relate.connect(str(Path(tmp) / "s.rl"))
        # a docstring/summary that imitates a body marker must be rejected
        with pytest.raises(ValueError):
            write_module_rows(db, [{"path": "m.py", "summary": "return x", "loc": 3}])
        count = next(iter(db.execute("MATCH (n) RETURN count(n) AS c")))["c"]
        assert count == 0, "rows were written despite the guard"
        db.close()


def test_writer_rejects_body_in_signature():
    with tempfile.TemporaryDirectory() as tmp:
        db = relate.connect(str(Path(tmp) / "s.rl"))
        write_module_rows(db, [{"path": "m.py", "summary": "", "loc": 1}])
        rows = assign_ids("m.py", public_symbols(ast.parse("def g():\n    pass\n")))
        rows[0]["signature"] = "def g()\n    pass"
        with pytest.raises(ValueError):
            write_public_api_rows(db, "m.py", rows)
        count = next(iter(db.execute("MATCH (n:PublicAPI) RETURN count(n) AS c")))["c"]
        assert count == 0
        db.close()
