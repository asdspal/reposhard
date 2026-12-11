#!/usr/bin/env python3
"""Check the hand-derived positions in expected.json against the fixture source (ast).

Run: python3 -B fixture_check.py   (from this directory)
It checks: every call site and import statement position, every definition position,
the symbol and test counts, and the unresolved-call texts. It does not build a graph;
stage 3 builds the extractor and compares its output with expected.json.
"""
import ast
import json
import os
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
expected = json.load(open(os.path.join(HERE, "expected.json"), encoding="utf-8"))
failures = []


def parse(rel):
    src = open(os.path.join(HERE, rel), encoding="utf-8").read()
    return src, ast.parse(src)


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


def node_at(tree, line, col, types):
    return [n for n in ast.walk(tree) if isinstance(n, types) and n.lineno == line and n.col_offset == col]


trees = {}
for rel in expected["files"]:
    if rel.endswith("__init__.py"):
        continue
    trees[rel] = parse(rel)

# Calls recorded in expected.calls (caller side is in pkg/a.py, pkg/b.py)
for c in expected["calls"]:
    file_ = "pkg/a.py" if c["caller"].startswith("py:pkg/a.py") else "pkg/b.py"
    src, tree = trees[file_]
    hits = [n for n in node_at(tree, c["call_line"], c["call_column"], ast.Call)
            if ast.get_source_segment(src, n).startswith(c["text"])]
    check(len(hits) == 1, f"call {c['text']!r} at {file_}:{c['call_line']}:{c['call_column']}")

# Imports
for imp in expected["imports"]:
    src, tree = trees[imp["importer"]]
    hits = [n for n in node_at(tree, imp["line"], imp["column"], (ast.Import, ast.ImportFrom))
            if ast.get_source_segment(src, n) == imp["statement"]]
    check(len(hits) == 1, f"import {imp['statement']!r} at {imp['importer']}:{imp['line']}:{imp['column']}")

# Unresolved entries that are imports or calls
for u in expected["unresolved"]:
    src, tree = trees[u["file"]]
    if u["text"].startswith("import"):
        hits = [n for n in node_at(tree, u["line"], u["column"], (ast.Import, ast.ImportFrom))
                if ast.get_source_segment(src, n) == u["text"]]
    else:
        hits = [n for n in node_at(tree, u["line"], u["column"], ast.Call)
                if ast.get_source_segment(src, n).startswith(u["text"])]
    check(len(hits) == 1, f"unresolved {u['reason']} {u['text']!r} at {u['file']}:{u['line']}:{u['column']}")

# Definitions: symbols (production) and tests
prod_defs = []
for rel, (src, tree) in trees.items():
    if rel.startswith("tests/"):
        continue
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            prod_defs.append((rel, n))
check(len(prod_defs) == len(expected["symbols"]),
      f"production definitions {len(prod_defs)} equal expected symbols {len(expected['symbols'])}")
for s in expected["symbols"]:
    name = s["qualified_name"].split(".")[-1]
    src, tree = trees[s["file"]]
    hits = [n for n in node_at(tree, s["start_line"], s["start_column"], (ast.FunctionDef, ast.ClassDef))
            if n.name == name]
    check(len(hits) == 1, f"symbol {s['qualified_name']} at {s['file']}:{s['start_line']}:{s['start_column']}")

for t in expected["tests"]:
    src, tree = trees[t["file"]]
    hits = [n for n in node_at(tree, t["start_line"], t["start_column"], ast.FunctionDef) if n.name == t["name"]]
    check(len(hits) == 1, f"test {t['name']} at {t['file']}:{t['start_line']}:{t['start_column']}")

test_defs = [n.name for n in ast.walk(trees["tests/test_a.py"][1])
             if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
check(len(test_defs) == len(expected["tests"]), f"test functions {sorted(test_defs)} equal expected tests")

# Direct TESTED_BY call sites recorded in tested_by
for tb in expected["tested_by"]:
    src, tree = trees["tests/test_a.py"]
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and n.lineno == tb["call_line"]]
    check(len(calls) >= 1, f"tested_by call at tests/test_a.py:{tb['call_line']} ({tb['via']})")

# Derived totals
check(len(expected["calls"]) == 4, "CALLS count 4 (two g calls, one f call, one self.n call)")
check(len(expected["imports"]) == 8, "IMPORTS count 8, one per import statement")
check(len(expected["tested_by"]) == 4, "TESTED_BY count 4, one per symbol and test pair")
check(expected["defined_in_count"] == len(expected["symbols"]), "DEFINED_IN count equals symbol count")
b = expected["blast"]
d1 = len(b["pkg/b.py:f depth 1"])
d2 = d1 + len(b["pkg/b.py:f depth 2 adds"])
d3 = d2 + len(b["pkg/b.py:f depth 3 adds"])
check(d1 == expected["expected_row_counts"]["pkg/b.py:f depth 1"] == 8, f"blast b.f depth 1 rows {d1} equal 8")
check(d2 == expected["expected_row_counts"]["pkg/b.py:f depth 2"] == 11, f"blast b.f depth 2 rows {d2} equal 11")
check(d3 == expected["expected_row_counts"]["pkg/b.py:f depth 3"] == 12, f"blast b.f depth 3 rows {d3} equal 12")
kn = len(b["pkg/b.py:K.n depth 3"])
check(kn == expected["expected_row_counts"]["pkg/b.py:K.n depth 3"] == 9, f"blast K.n depth 3 rows {kn} equal 9")
check(not any(r["relation"] == "test" for r in b["pkg/b.py:K.n depth 3"]),
      "K.n depth 3 has no test row (test_k is reachable only at depth 2)")
depth2_imports = [r for r in b["pkg/b.py:f depth 2 adds"] if r["relation"] == "import"]
check(len(depth2_imports) == 3 and len(b["pkg/b.py:f depth 3 adds"]) == 1,
      "depth 2 and depth 3 import results differ by exactly the e.py row")

print("RESULT:", "PASS" if not failures else f"FAIL ({len(failures)})")
sys.exit(0 if not failures else 1)
