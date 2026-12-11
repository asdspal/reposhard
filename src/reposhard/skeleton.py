"""Module discovery and skeleton shard rows (M2.1).

Module rows hold path, summary and loc. The summary is the first line of the
module docstring cut to 160 characters; test files are excluded (A-302).
"""

import ast
import os


def is_test_file(relpath):
    base = os.path.basename(relpath)
    return (base.startswith("test_") and base.endswith(".py")) or base.endswith("_test.py")


def python_files(repo):
    out = []
    for base, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "__pycache__"))
        for name in sorted(files):
            if name.endswith(".py"):
                out.append(os.path.relpath(os.path.join(base, name), repo).replace(os.sep, "/"))
    return sorted(out)


def module_summary(source):
    """Blueprint 7.1: first line of the module docstring (empty if none), then
    a space, then the public top-level names in source order separated by
    spaces, truncated to 160 characters."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ""
    doc = ast.get_docstring(tree)
    first = doc.split("\n", 1)[0].strip() if doc else ""
    names = [
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and not node.name.startswith("_")
    ]
    return (first + " " + " ".join(names))[:160]


def discover_modules(repo):
    """Module rows for every non-test .py file under repo."""
    rows = []
    for rel in python_files(repo):
        if is_test_file(rel):
            continue
        with open(os.path.join(repo, rel), errors="replace") as fh:
            source = fh.read()
        loc = sum(1 for line in source.splitlines() if line.strip())
        rows.append({"path": rel, "summary": module_summary(source), "loc": loc})
    return rows


def write_module_rows(db, rows):
    """Write Module {path, summary, loc} nodes into the skeleton shard."""
    from reposhard.bodyguard import assert_no_body

    assert_no_body([r["summary"] for r in rows] + [r["path"] for r in rows])
    if rows:
        db.execute(
            "UNWIND $rows AS r CREATE (:Module {path: r.path, summary: r.summary, loc: r.loc})",
            {"rows": rows},
        )


def write_public_api_rows(db, module_path, rows):
    """Write PublicAPI rows and EXPOSES edges for one module.

    An EXPOSES row whose module differs from its PublicAPI is rejected
    (OD-006 item 6, OD-010 item 4).
    """
    from reposhard.bodyguard import assert_no_body

    for row in rows:
        if not row["id"].startswith(f"py:{module_path}:"):
            raise ValueError(f"EXPOSES module mismatch: {row['id']} under {module_path}")
    assert_no_body([r["signature"] for r in rows])
    params = [
        {
            "module_path": module_path,
            "id": row["id"],
            "name": row["qualname"],
            "kind": row["kind"],
            "api_kind": row["kind"],
            "start_line": row["start_line"],
            "signature": row["signature"],
        }
        for row in rows
    ]
    if params:
        db.execute(
            "UNWIND $rows AS r "
            "MATCH (m:Module {path: r.module_path}) "
            "CREATE (p:PublicAPI {id: r.id, name: r.name, kind: r.kind, api_kind: r.api_kind,"
            " module_path: r.module_path, start_line: r.start_line, signature: r.signature}) "
            "CREATE (m)-[:EXPOSES]->(p)",
            {"rows": params},
        )
