"""M2.6 acceptance: rows of the built deps.rl equal expected.json."""
import ast
import json
import tempfile
from pathlib import Path

import relate

from reposhard.calls import resolve_repo_calls
from reposhard.deps import (
    extract_imports,
    extract_symbols,
    extract_tests,
    is_test_file,
    write_call_rows,
    write_deps_rows,
    write_import_rows,
    write_tested_by_rows,
)
from reposhard.names import repo_module_files

FIXTURE = Path(__file__).resolve().parent / "deps_fixture"


def _build(tmp):
    want = json.loads((FIXTURE / "expected.json").read_text())
    index = repo_module_files(str(FIXTURE))
    symbols = []
    tests = []
    files = []
    symbols_by_file = {}
    import_rows = []
    unresolved = []
    for rel in want["files"]:
        tree = ast.parse((FIXTURE / rel).read_text())
        files.append(rel)
        if is_test_file(rel):
            tests.extend(extract_tests(rel, tree))
        else:
            rows = extract_symbols(rel, tree)
            symbols_by_file[rel] = rows
            symbols.extend(rows)
        irows, iunres = extract_imports(rel, tree, index, str(FIXTURE / rel))
        import_rows.extend(irows)
        unresolved.extend(iunres)
    result = resolve_repo_calls(str(FIXTURE), want["files"], index, symbols_by_file)
    unresolved.extend(result["unresolved"])

    db = relate.connect(str(Path(tmp) / "deps.rl"))
    write_deps_rows(db, files, symbols, tests)
    write_import_rows(db, import_rows)
    write_call_rows(db, result["calls"])
    write_tested_by_rows(db, result["tested_by"])
    return db, want, unresolved


def test_deps_nodes_edges_rows_equal_expected():
    with tempfile.TemporaryDirectory() as tmp:
        db, want, unresolved = _build(tmp)
        q = lambda s: list(db.execute(s))
        assert len(q("MATCH (f:File) RETURN f")) == 7
        assert len(q("MATCH (s:Symbol) RETURN s")) == len(want["symbols"])
        assert len(q("MATCH (t:Test) RETURN t")) == len(want["tests"])
        assert len(q("MATCH ()-[r:DEFINED_IN]->() RETURN r")) == want["defined_in_count"]
        assert len(q("MATCH ()-[r:IMPORTS]->() RETURN r")) == len(want["imports"])
        assert len(q("MATCH ()-[r:CALLS]->() RETURN r")) == len(want["calls"])
        assert len(q("MATCH ()-[r:TESTED_BY]->() RETURN r")) == len(want["tested_by"])

        sym_rows = q("MATCH (s:Symbol)-[:DEFINED_IN]->(f:File) "
                     "RETURN s.id AS id, s.start_line AS start_line, f.path AS file")
        want_syms = sorted((s["id"], s["start_line"], s["file"]) for s in want["symbols"])
        got_syms = sorted((r["id"], r["start_line"], r["file"]) for r in sym_rows)
        assert got_syms == want_syms

        imp_rows = q("MATCH (a:File)-[r:IMPORTS]->(b:File) RETURN a.path AS importer,"
                     " b.path AS imported, r.line AS line, r.column AS column, r.statement AS statement")
        key = lambda r: (r["importer"], r["line"], r["column"])
        assert sorted(map(tuple, [tuple(r[k] for k in ("importer", "imported", "line", "column", "statement")) for r in imp_rows])) == \
            sorted(tuple(w[k] for k in ("importer", "imported", "line", "column", "statement")) for w in want["imports"])

        call_rows = q("MATCH (a:Symbol)-[r:CALLS]->(b:Symbol) RETURN a.id AS caller, b.id AS callee,"
                      " r.line AS line, r.column AS column")
        assert sorted((r["caller"], r["callee"], r["line"], r["column"]) for r in call_rows) == \
            sorted((w["caller"], w["callee"], w["call_line"], w["call_column"]) for w in want["calls"])
        db.close()

    reasons = sorted(u["reason"] for u in unresolved)
    want_reasons = sorted(u["reason"] for u in want["unresolved"])
    assert reasons == want_reasons, f"unresolved reasons {reasons} != {want_reasons}"
