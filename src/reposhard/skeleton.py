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
    try:
        doc = ast.get_docstring(ast.parse(source))
    except SyntaxError:
        doc = None
    if not doc:
        return ""
    first = doc.split("\n", 1)[0].strip()
    return first[:160]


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
    if rows:
        db.execute(
            "UNWIND $rows AS r CREATE (:Module {path: r.path, summary: r.summary, loc: r.loc})",
            {"rows": rows},
        )
