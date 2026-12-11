"""M3.5 acceptance: one row per cell of blueprint 9.2 (errors, not clamps).

Wrong types raise InvalidParams (-> JSON-RPC -32602, OD-006 Q-103); in-type
boundary breaches return their one catalogue code with truncated false.
"""
import pytest

from reposhard import args
from reposhard.args import ArgumentError, ArgumentTooLong, InvalidParams
from reposhard.envelope import error, success

ORIENT_ROWS = [
    # (query, k, expected outcome)
    ("settings timeout", None, ("ok", "settings timeout", 5)),
    ("single", 1, ("ok", "single", 1)),
    ("single", 20, ("ok", "single", 20)),
    ("   ", None, ("error", "empty_query")),
    ("", None, ("error", "empty_query")),
    ("x", 0, ("error", "bad_k")),
    ("x", -1, ("error", "bad_k")),
    ("x", 21, ("error", "bad_k")),
    ("x", 100, ("error", "bad_k")),
]

BLAST_ROWS = [
    ("py:mod.Func", None, ("ok", "py:mod.Func", 3)),
    ("py:mod.Func", 1, ("ok", "py:mod.Func", 1)),
    ("py:mod.func(arg)", 3, ("ok", "py:mod.func(arg)", 3)),
    ("mod.Func", None, ("error", "unknown_symbol")),  # no py: prefix (A-304)
    ("py:mod.Func", 0, ("error", "bad_depth")),
    ("py:mod.Func", -2, ("error", "bad_depth")),
    ("py:mod.Func", 4, ("error", "bad_depth")),
]

HIDDEN_ROWS = [
    ("pkg/mod.py", None, ("ok", "pkg/mod.py", 0.3)),
    ("pkg/mod.py", 0.0, ("ok", "pkg/mod.py", 0.0)),
    ("pkg/mod.py", 1.0, ("ok", "pkg/mod.py", 1.0)),
    ("../outside.py", None, ("error", "path_outside_repo")),
    ("/abs/path.py", None, ("error", "path_outside_repo")),
    ("pkg/../../etc/passwd", None, ("error", "path_outside_repo")),
    ("pkg/mod.py", -0.1, ("error", "bad_min_weight")),
    ("pkg/mod.py", 1.1, ("error", "bad_min_weight")),
]

WRONG_TYPES = [
    ("orient", {"query": 5, "k": 1}),
    ("orient", {"query": None, "k": 1}),
    ("orient", {"query": "x", "k": "5"}),
    ("orient", {"query": "x", "k": 1.5}),
    ("orient", {"query": "x", "k": True}),
    ("blast", {"symbol_id": 7, "depth": 1}),
    ("blast", {"symbol_id": "py:a.b", "depth": "3"}),
    ("blast", {"symbol_id": "py:a.b", "depth": True}),
    ("hidden", {"file_path": 3, "min_weight": 0.3}),
    ("hidden", {"file_path": "a.py", "min_weight": "0.3"}),
]


@pytest.mark.parametrize("query,k,want", ORIENT_ROWS)
def test_orient_rows(query, k, want):
    try:
        out = args.validate_orient(query, k)
        assert ("ok", out["query"], out["k"]) == want
    except ArgumentError as exc:
        assert ("error", exc.code) == want


@pytest.mark.parametrize("symbol_id,depth,want", BLAST_ROWS)
def test_blast_rows(symbol_id, depth, want):
    try:
        out = args.validate_blast(symbol_id, depth)
        assert ("ok", out["symbol_id"], out["depth"]) == want
    except ArgumentError as exc:
        assert ("error", exc.code) == want


@pytest.mark.parametrize("file_path,min_weight,want", HIDDEN_ROWS)
def test_hidden_rows(file_path, min_weight, want):
    try:
        out = args.validate_hidden(file_path, min_weight)
        assert ("ok", out["file_path"], out["min_weight"]) == want
    except ArgumentError as exc:
        assert ("error", exc.code) == want


@pytest.mark.parametrize("tool,kwargs", WRONG_TYPES)
def test_wrong_types_raise_invalid_params(tool, kwargs):
    fn = {"orient": args.validate_orient, "blast": args.validate_blast,
          "hidden": args.validate_hidden}[tool]
    with pytest.raises(InvalidParams):
        fn(*kwargs.values())


def test_argument_too_long():
    with pytest.raises(ArgumentTooLong) as exc:
        args.validate_orient("x" * 4097, None)
    assert exc.value.field == "query" and exc.value.limit == 4096
    with pytest.raises(ArgumentTooLong) as exc:
        args.validate_blast("py:" + "x" * 1025, None)
    assert exc.value.field == "symbol_id" and exc.value.limit == 1024
    with pytest.raises(ArgumentTooLong) as exc:
        args.validate_hidden("x" * 1025, None)
    assert exc.value.field == "file_path" and exc.value.limit == 1024
    args.validate_orient("x" * 4096, None)  # exactly at the limit passes


def test_error_envelope_shape():
    env = error("bad_k")
    assert env["ok"] is False
    assert env["truncated"] is False
    assert env["error"]["code"] == "bad_k"
    assert env["error"]["fix"] == "use k from 1 to 20"
    assert env["error"]["candidates"] == []
    assert env["shard"] == {"name": None, "sha256": None, "generation": None}
    assert "rows" not in env, "no rows are returned with an error"


def test_success_envelope_shape():
    env = success([{"a": 1}], "deps.rl", "ab" * 32, "gen-x-y", truncated=False)
    assert env["ok"] is True
    assert env["truncated"] is False
    assert env["count"] == 1
    assert env["rows"] == [{"a": 1}]
    assert env["shard"]["name"] == "deps.rl"
    assert len(env["shard"]["sha256"]) == 64
