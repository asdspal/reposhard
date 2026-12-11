"""M5.1/R-010: the committed sample shards of psf/requests at the pin."""
import json
from pathlib import Path

import pytest

from reposhard.store import open_store

ROOT = Path(__file__).resolve().parent.parent.parent
SHARDS = ROOT / "shards"
PIN = "76dfda3dbbe33933fa68700320ad889a3b97aa6a"


@pytest.fixture(scope="module")
def manifest():
    pointer = SHARDS / "current"
    assert pointer.exists(), "shards/current does not exist (no_current_generation)"
    generation = pointer.read_text().strip()
    text = (SHARDS / "generations" / generation / "manifest.json").read_text()
    return json.loads(text), generation


def test_source_commit_is_the_pin(manifest):
    man, _gen = manifest
    assert man["source_commit"] == PIN


def test_manifest_generation_name_matches_pointer(manifest):
    man, generation = manifest
    assert man["generation"] == generation
    assert generation.startswith("gen-" + PIN[:12] + "-")


def test_every_shard_hash_matches(manifest):
    from reposhard.generation import shard_sha256
    man, generation = manifest
    for name, entry in sorted(man["shards"].items()):
        path = SHARDS / "generations" / generation / name
        assert path.exists(), name
        assert shard_sha256(str(path)) == entry["sha256"], name


def test_aggregate_counts_match_the_shards(manifest):
    man, generation = manifest
    for name, entry in sorted(man["shards"].items()):
        conn = open_store(str(SHARDS / "generations" / generation / name), read_only=True)
        try:
            nodes = conn.execute("MATCH (n) RETURN count(n) AS c").fetchall()[0]["c"]
            edges = conn.execute("MATCH ()-[e]->() RETURN count(e) AS c").fetchall()[0]["c"]
        finally:
            conn.close()
        assert nodes == entry["nodes"], (name, nodes, entry["nodes"])
        assert edges == entry["edges"], (name, edges, entry["edges"])


def test_public_api_and_exposes_counts_match_hand_recorded(manifest):
    expected = json.loads(
        (Path(__file__).parent / "expected_api_counts.json").read_text())
    _man, generation = manifest
    conn = open_store(str(SHARDS / "generations" / generation / "skeleton.rl"),
                      read_only=True)
    try:
        api = conn.execute("MATCH (p:PublicAPI) RETURN count(p) AS c").fetchall()[0]["c"]
        exposes = conn.execute(
            "MATCH ()-[e:EXPOSES]->() RETURN count(e) AS c").fetchall()[0]["c"]
    finally:
        conn.close()
    assert api == expected["public_api"]
    assert exposes == expected["exposes"]
