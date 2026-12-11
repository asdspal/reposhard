"""M2.2 acceptance: symbol_id derivation against deps fixture expected.json."""
import ast
import json
from pathlib import Path

from reposhard.pyparse import public_symbols
from reposhard.symbol_id import assign_ids, symbol_id

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def _fixture_symbols():
    out = []
    base = FIXTURES / "deps_fixture"
    for path in sorted((base / "pkg").glob("*.py")):
        rel = "pkg/" + path.name
        tree = ast.parse(path.read_text())
        out.append((rel, public_symbols(tree)))
    return out


def test_ids_match_expected_json():
    want = json.loads((FIXTURES / "deps_fixture/expected.json").read_text())
    want_ids = {}
    for sym in want["symbols"]:
        key = (sym["file"], sym["qualified_name"], sym["start_line"])
        want_ids[key] = sym["id"]
    got = {}
    for rel, rows in _fixture_symbols():
        for row in assign_ids(rel, rows):
            got[(rel, row["qualname"], row["start_line"])] = row["id"]
    assert len(got) == len(want_ids)
    for key, wid in want_ids.items():
        assert got.get(key) == wid, f"{key}: got {got.get(key)}, want {wid}"


def test_duplicate_gets_suffix_2():
    rows = public_symbols(ast.parse("def h():\n    pass\ndef h():\n    pass\n"))
    ids = [r["id"] for r in assign_ids("m.py", rows)]
    assert ids[0] == ids[1].split("#")[0] or ids[1].endswith("#2")
    assert ids[1] == ids[0] + "#2"


def test_signature_change_changes_id():
    a = symbol_id("m.py", "f", "function", "f(x)")
    b = symbol_id("m.py", "f", "function", "f(x, y)")
    assert a != b
    # moving within a file keeps the id (no line numbers in the grammar)
    assert symbol_id("m.py", "f", "function", "f(x)") == a
