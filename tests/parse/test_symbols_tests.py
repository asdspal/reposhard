"""M2.3 acceptance: Symbol, Test and DEFINED_IN rows in deps.rl."""
import json
import tempfile
from pathlib import Path

import relate

from reposhard.deps import (
    extract_symbols,
    extract_tests,
    is_test_file,
    parse_sources,
    write_deps_rows,
)

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def _expected():
    return json.loads((FIXTURES / "deps_fixture/expected.json").read_text())


def _files():
    return [str(FIXTURES / "deps_fixture" / f) for f in _expected()["files"]]


def test_test_file_discovery():
    assert is_test_file("tests/test_a.py")
    assert is_test_file("tests/foo_test.py")
    assert not is_test_file("pkg/a.py")
    assert not is_test_file("pkg/testutils.py")


def test_symbols_match_expected():
    rows = []
    for rel in _expected()["files"]:
        if is_test_file(rel):
            continue
        full = FIXTURES / "deps_fixture" / rel
        import ast
        rows.extend(extract_symbols(rel, ast.parse(full.read_text())))
    want = _expected()["symbols"]
    assert len(rows) == len(want) == 9
    by_key = {(s["file"], s["qualified_name"], s["start_line"]): s for s in want}
    for row in rows:
        sym = by_key[(row["file"], row["qualname"], row["start_line"])]
        assert row["id"] == sym["id"]
        assert row["signature"] == sym["signature"]
        assert row["kind"] == sym["kind"]
        assert row["start_column"] == sym["start_column"]


def test_tests_match_expected():
    rows = extract_tests("tests/test_a.py", __import__("ast").parse(
        (FIXTURES / "deps_fixture/tests/test_a.py").read_text()))
    want = _expected()["tests"]
    assert len(rows) == len(want) == 3
    for row, w in zip(rows, want):
        assert row["id"] == w["id"]
        assert row["name"] == w["name"]
        assert row["start_line"] == w["start_line"]
        assert row["signature"] == w["signature"]


def test_defined_in_counts_reopen():
    with tempfile.TemporaryDirectory() as tmp:
        db = relate.connect(str(Path(tmp) / "deps.rl"))
        import ast
        symbols = []
        tests = []
        files = []
        for rel in _expected()["files"]:
            tree = ast.parse((FIXTURES / "deps_fixture" / rel).read_text())
            files.append(rel)
            if is_test_file(rel):
                tests.extend(extract_tests(rel, tree))
            else:
                symbols.extend(extract_symbols(rel, tree))
        write_deps_rows(db, files, symbols, tests)
        syms = next(iter(db.execute("MATCH (s:Symbol) RETURN count(s) AS c")))["c"]
        tst = next(iter(db.execute("MATCH (t:Test) RETURN count(t) AS c")))["c"]
        din = next(iter(db.execute("MATCH ()-[r:DEFINED_IN]->() RETURN count(r) AS c")))["c"]
        fn = next(iter(db.execute("MATCH (f:File) RETURN count(f) AS c")))["c"]
        # every Symbol has exactly one DEFINED_IN
        bad = list(db.execute(
            "MATCH (s:Symbol) OPTIONAL MATCH (s)-[r:DEFINED_IN]->(:File) "
            "WITH s, count(r) AS c WHERE c <> 1 RETURN s.id AS id"))
        db.close()
    assert syms == 9
    assert tst == 3
    assert din == _expected()["defined_in_count"] == 9
    assert fn == 7
    assert bad == []


def test_syntax_error_skipped_as_parse_error(tmp_path):
    (tmp_path / "good.py").write_text("def f():\n    pass\n")
    (tmp_path / "bad.py").write_text("def broken(:\n")
    parsed, skipped = parse_sources(str(tmp_path), ["good.py", "bad.py"])
    assert [rel for rel, _ in parsed] == ["good.py"]
    assert skipped == [{"path": "bad.py", "reason": "parse_error"}]
