"""M2.5 acceptance: call resolution, classification, TESTED_BY pairs."""
import ast
import json
from pathlib import Path

from reposhard.calls import classify_file_calls, resolve_repo_calls
from reposhard.deps import extract_symbols, is_test_file
from reposhard.names import repo_module_files

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def _deps_index():
    base = FIXTURES / "deps_fixture"
    return base, repo_module_files(str(base))


def _symbol_index(base, index):
    out = {}
    want = json.loads((base / "expected.json").read_text())
    for rel in want["files"]:
        if is_test_file(rel):
            continue
        tree = ast.parse((base / rel).read_text())
        out[rel] = extract_symbols(rel, tree)
    return out


def test_every_call_site_has_exactly_one_class():
    base = FIXTURES / "precedence"
    for rel in ("app.py", "tests/test_calls.py"):
        tree = ast.parse((base / rel).read_text())
        classes = classify_file_calls(rel, tree)
        total = sum(1 for n in ast.walk(tree) if isinstance(n, ast.Call))
        assert len(classes) == total, f"{rel}: {len(classes)} classified of {total} ast.Call"
        assert len(set(classes.values())) or total == 0
    # spike S-19 part B expectations
    tree = ast.parse((FIXTURES / "precedence/tests/test_calls.py").read_text())
    classes = classify_file_calls("tests/test_calls.py", tree)
    by_line = {line: cls for (line, col), cls in classes.items()}
    assert by_line == {4: "module_level_call", 8: "non_test_context", 13: "non_test_context",
                       17: "non_test_context", 22: "non_test_context", 26: "resolve_test"}
    tree = ast.parse((FIXTURES / "precedence/app.py").read_text())
    classes = classify_file_calls("app.py", tree)
    by_line = {line: cls for (line, col), cls in classes.items()}
    assert by_line == {8: "non_production_caller", 12: "resolve_production"}


def test_deps_fixture_calls_and_tested_by():
    base, index = _deps_index()
    symbols = _symbol_index(base, index)
    want = json.loads((base / "expected.json").read_text())
    result = resolve_repo_calls(str(base), want["files"], index, symbols)

    got_calls = sorted(
        (c["caller"], c["callee"], c["line"], c["column"]) for c in result["calls"])
    want_calls = sorted(
        (c["caller"], c["callee"], c["call_line"], c["call_column"]) for c in want["calls"])
    assert got_calls == want_calls, f"calls differ:\ngot {got_calls}\nwant {want_calls}"

    got_tb = sorted((t["symbol"], t["test"], t["call_line"]) for t in result["tested_by"])
    want_tb = sorted((t["symbol"], t["test"], t["call_line"]) for t in want["tested_by"])
    assert got_tb == want_tb, f"tested_by differ:\ngot {got_tb}\nwant {want_tb}"


def test_unresolved_entries_match_expected():
    base, index = _deps_index()
    symbols = _symbol_index(base, index)
    want = json.loads((base / "expected.json").read_text())
    result = resolve_repo_calls(str(base), want["files"], index, symbols)
    unresolved = result["unresolved"]
    # the call-site unresolved entries (imports are checked in M2.4)
    want_calls = [u for u in want["unresolved"] if u["reason"] in
                  ("ambiguous_name", "qualified_call_unsupported", "non_test_context")]
    got = sorted((u["file"], u["line"], u["column"], u["reason"]) for u in unresolved)
    want_sorted = sorted((u["file"], u["line"], u["column"], u["reason"]) for u in want_calls)
    for w in want_sorted:
        assert w in got, f"missing unresolved {w}; got {got}"
    amb = [u for u in unresolved if u["reason"] == "ambiguous_name"]
    assert len(amb) == 1
    assert amb[0]["candidates"] == want["unresolved"][1]["candidates"]


def test_helper_call_is_non_test_context():
    base, _index = _deps_index()
    tree = ast.parse((base / "tests/test_a.py").read_text())
    classes = classify_file_calls("tests/test_a.py", tree)
    # line 9: call_one() inside helper() -> non_test_context
    assert classes[(9, 4)] == "non_test_context"
