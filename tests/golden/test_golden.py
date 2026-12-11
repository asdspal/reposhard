"""M5.2/R-010/R-003: golden query tests on the committed shards.

Expected rows come from tests/golden/expected.json, derived from the pinned
source and its git history by tests/golden/derive_expected.py — never from
the tool. A second run of every tool must return identical bytes (NFR-01).
"""
import json
from pathlib import Path

import pytest

from reposhard.tools.blast import reposhard_blast_radius
from reposhard.tools.hidden import reposhard_hidden_coupling
from reposhard.tools.orient import reposhard_orient

ROOT = Path(__file__).resolve().parent.parent.parent
SHARDS = ROOT / "shards"
EXPECTED = json.loads((ROOT / "tests" / "golden" / "expected.json").read_text())

BLAST_FIELDS = ["relation", "file", "line", "column", "call_line", "call_column",
                "signature", "depth", "node_id"]


def slim(rows):
    return [{k: r[k] for k in BLAST_FIELDS} for r in rows]


def test_expected_file_exists():
    assert (ROOT / "tests" / "golden" / "expected.json").exists()


@pytest.fixture(scope="module")
def shard_dir():
    assert (SHARDS / "current").exists(), "shards/current missing"
    return str(SHARDS)


def test_blast_golden_rows(shard_dir):
    seed = EXPECTED["seed_symbol_id"]
    for depth in ("1", "2", "3"):
        result = reposhard_blast_radius(shard_dir, seed, int(depth))
        assert "rows" in result, result
        assert slim(result["rows"]) == EXPECTED["blast"][depth], depth
        assert result["truncated"] is False


def test_orient_golden_rows(shard_dir):
    golden = EXPECTED["orient"]
    result = reposhard_orient(shard_dir, golden["query"], golden["k"])
    assert result["count"] == golden["total"]
    assert result["truncated"] is golden["truncated"]
    rows = result["rows"]
    assert len(rows) == len(golden["rows"])
    for actual, want in zip(rows, golden["rows"]):
        assert actual["row_kind"] == want["row_kind"]
        assert actual["path"] == want["path"]
        assert actual["score"] == want["score"]
        if want["row_kind"] == "PublicAPI":
            assert actual["name"] == want["name"]
            assert actual["api_kind"] == want["api_kind"]


def test_hidden_golden_rows(shard_dir):
    golden = EXPECTED["hidden"]
    result = reposhard_hidden_coupling(shard_dir, golden["file"])
    rows = result["rows"]
    assert len(rows) == len(golden["rows"])
    for actual, want in zip(rows, golden["rows"]):
        assert actual["path"] == want["path"]
        assert actual["count"] == want["count"]
        assert actual["weight"] == want["weight"]
        assert actual["churn_score"] == want["churn_score"]


def test_two_runs_are_byte_identical(shard_dir):
    seed = EXPECTED["seed_symbol_id"]
    for tool, args in (
        (reposhard_orient, ("morsel", 5)),
        (reposhard_blast_radius, (seed, 3)),
        (reposhard_hidden_coupling, (EXPECTED["hidden"]["file"],)),
    ):
        first = json.dumps(tool(shard_dir, *args), sort_keys=True)
        second = json.dumps(tool(shard_dir, *args), sort_keys=True)
        assert first == second
