"""deps.rl extraction: File, Symbol, Test and DEFINED_IN rows (M2.3).

A file with a SyntaxError is skipped with reason parse_error and the walk
continues (OD-007 item 8).
"""

import ast
import os

from reposhard.pyparse import production_symbols
from reposhard.symbol_id import assign_ids


def is_test_file(relpath):
    base = os.path.basename(relpath)
    return (base.startswith("test_") and base.endswith(".py")) or base.endswith("_test.py")


def parse_sources(repo, relpaths):
    """Parse each file; syntax errors are skipped with reason parse_error."""
    parsed = []
    skipped = []
    for rel in relpaths:
        with open(os.path.join(repo, rel), errors="replace") as fh:
            source = fh.read()
        try:
            parsed.append((rel, ast.parse(source)))
        except SyntaxError:
            skipped.append({"path": rel, "reason": "parse_error"})
    return parsed, skipped


def extract_symbols(relpath, tree):
    """Production Symbol rows of one non-test file, ids assigned."""
    rows = assign_ids(relpath, production_symbols(tree))
    for row in rows:
        row["file"] = relpath
    return rows


def extract_tests(relpath, tree):
    """Test rows: top-level test_ functions of a test file (A-105 #n suffix)."""
    rows = []
    seen = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            base_id = f"{relpath}::{node.name}"
            seen[base_id] = seen.get(base_id, 0) + 1
            tid = base_id if seen[base_id] == 1 else f"{base_id}#{seen[base_id]}"
            args = ", ".join(a.arg for a in node.args.args)
            rows.append({
                "id": tid,
                "path": relpath,
                "name": node.name,
                "start_line": node.lineno,
                "start_column": node.col_offset,
                "signature": f"def {node.name}({args})",
            })
    rows.sort(key=lambda r: (r["start_line"], r["start_column"]))
    return rows


def write_deps_rows(db, files, symbols, tests):
    """Write File, Symbol, Test nodes and DEFINED_IN edges into deps.rl."""
    if files:
        db.execute(
            "UNWIND $rows AS r CREATE (:File {path: r.path, lang: 'python'})",
            {"rows": [{"path": f} for f in files]},
        )
    if symbols:
        db.execute(
            "UNWIND $rows AS r CREATE (:Symbol {id: r.id, name: r.name, kind: r.kind,"
            " signature: r.signature, start_line: r.start_line, start_column: r.start_column,"
            " end_line: r.end_line})",
            {"rows": [
                {
                    "id": s["id"], "name": s["qualname"], "kind": s["kind"],
                    "signature": s["signature"], "start_line": s["start_line"],
                    "start_column": s["start_column"], "end_line": s["end_line"],
                }
                for s in symbols
            ]},
        )
        db.execute(
            "UNWIND $rows AS r MATCH (s:Symbol {id: r.id}), (f:File {path: r.file})"
            " CREATE (s)-[:DEFINED_IN]->(f)",
            {"rows": [{"id": s["id"], "file": s["file"]} for s in symbols]},
        )
    if tests:
        db.execute(
            "UNWIND $rows AS r CREATE (:Test {id: r.id, path: r.path, name: r.name,"
            " start_line: r.start_line, start_column: r.start_column, signature: r.signature})",
            {"rows": tests},
        )
