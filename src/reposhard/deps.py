"""deps.rl extraction: File, Symbol, Test and DEFINED_IN rows (M2.3).

A file with a SyntaxError is skipped with reason parse_error and the walk
continues (OD-007 item 8).
"""

import ast
import os

from reposhard.names import bind_from_import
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
    from reposhard.bodyguard import assert_no_body

    assert_no_body([s["signature"] for s in symbols] + [t_["signature"] for t_ in tests])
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


def extract_imports(relpath, tree, index, fullpath):
    """IMPORTS rows and unresolved entries of one file (blueprint 7.0a).

    One row per import statement that resolves to exactly one repository
    file. External imports, structural ambiguity and unresolved names give
    unresolved entries instead. Definition-level ambiguity inside one file
    still yields the file edge; the ambiguity surfaces at call sites.
    """
    with open(fullpath, errors="replace") as fh:
        source = fh.read()
    rows = []
    unresolved = []

    def unres(node, reason, text, candidates=None):
        entry = {"file": relpath, "line": node.lineno, "column": node.col_offset,
                 "reason": reason, "text": text}
        if candidates:
            entry["candidates"] = candidates
        unresolved.append(entry)

    def one_line(node):
        # parenthesized imports span lines in the source; the stored statement is
        # the logical import statement collapsed to one line (the no-body guard
        # rejects multi-line strings, and the statement is one logical line)
        segment = ast.get_source_segment(source, node) or ""
        return " ".join(segment.split())

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                text = one_line(node)
                target = index.module_file(alias.name)
                if target is None:
                    unres(node, "external_import", text)
                else:
                    rows.append({"importer": relpath, "imported": target,
                                 "line": node.lineno, "column": node.col_offset,
                                 "statement": text})
                break  # one row per statement; multi-alias imports use the first
        elif isinstance(node, ast.ImportFrom):
            text = one_line(node)
            module = index.resolve_module(relpath, node.module, node.level)
            if not module:
                unres(node, "external_import", text)
                continue
            base = module.replace(".", "/")
            if not index.has(base + ".py") and not index.has(base + "/__init__.py"):
                unres(node, "external_import", text)
                continue
            # one row per statement: resolve the first alias for the file edge
            alias = node.names[0]
            status, detail = bind_from_import(index, module, alias.name)
            if status == "external_import":
                unres(node, "external_import", text)
            elif status == "ambiguous_import" and detail and ":" not in str(detail[0]):
                # structural ambiguity: two candidate files, no single edge target
                unres(node, "ambiguous_import", text, detail)
            else:
                # the file edge follows the module resolution, not the name
                # binding: deps fixture evidence (from .d import h, from .c import h)
                # writes the edge even when the name binding fails or is ambiguous;
                # binding failures surface at call sites instead
                target = detail if status == "submodule" else index.module_file(module)
                if target is not None:
                    rows.append({"importer": relpath, "imported": target,
                                 "line": node.lineno, "column": node.col_offset,
                                 "statement": text})
    rows.sort(key=lambda r: (r["line"], r["column"]))
    unresolved.sort(key=lambda r: (r["line"], r["column"]))
    return rows, unresolved


def write_import_rows(db, rows):
    """IMPORTS edges: importer File to imported File, one row per statement."""
    if rows:
        db.execute(
            "UNWIND $rows AS r MATCH (a:File {path: r.importer}), (b:File {path: r.imported})"
            " CREATE (a)-[:IMPORTS {line: r.line, column: r.column, statement: r.statement}]->(b)",
            {"rows": rows},
        )


def write_call_rows(db, rows):
    """CALLS edges: caller Symbol to callee Symbol, one row per call site."""
    if rows:
        db.execute(
            "UNWIND $rows AS r MATCH (a:Symbol {id: r.caller}), (b:Symbol {id: r.callee})"
            " CREATE (a)-[:CALLS {line: r.line, column: r.column}]->(b)",
            {"rows": rows},
        )


def write_tested_by_rows(db, rows):
    """TESTED_BY edges: Symbol to Test, one row per distinct pair."""
    if rows:
        db.execute(
            "UNWIND $rows AS r MATCH (s:Symbol {id: r.symbol}), (t:Test {id: r.test})"
            " CREATE (s)-[:TESTED_BY]->(t)",
            {"rows": rows},
        )
