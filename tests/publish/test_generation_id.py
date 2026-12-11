"""M3.1 acceptance: canonical id8 and the publish decision (ported from S-20)."""
import hashlib

import pytest

from reposhard.generation import canonical_bytes, generation_name, id8, publish_decision

COMMIT = "76dfda3dbbe33933fa68700320ad889a3b97aa6a"


def shard_set(nodes_skeleton, nodes_deps, edges_deps, nodes_evo, edges_evo):
    return [
        {"name": "skeleton.rl", "sha256": hashlib.sha256(b"skeleton").hexdigest(),
         "nodes": nodes_skeleton, "edges": 616},
        {"name": "deps.rl", "sha256": hashlib.sha256(b"deps").hexdigest(),
         "nodes": nodes_deps, "edges": edges_deps},
        {"name": "evolution.rl", "sha256": hashlib.sha256(b"evolution").hexdigest(),
         "nodes": nodes_evo, "edges": edges_evo},
    ]


def base():
    return shard_set(37 + 616, 395, 108, 395, 1629)


def test_identical_input_identical_id8():
    a = canonical_bytes(1, COMMIT, base())
    assert id8(a) == id8(canonical_bytes(1, COMMIT, base()))


def test_shard_order_does_not_change_id8():
    a = canonical_bytes(1, COMMIT, base())
    assert id8(a) == id8(canonical_bytes(1, COMMIT, list(reversed(base()))))


def test_altered_counts_change_id8():
    a = canonical_bytes(1, COMMIT, base())
    altered = shard_set(37 + 616, 396, 108, 395, 1629)
    b = canonical_bytes(1, COMMIT, altered)
    assert a != b
    assert id8(a) != id8(b)
    altered_edges = shard_set(37 + 616, 395, 109, 395, 1629)
    assert id8(a) != id8(canonical_bytes(1, COMMIT, altered_edges))


def test_extra_shard_key_does_not_change_id8():
    with_extra = [dict(s, bytes=100) for s in base()]
    assert canonical_bytes(1, COMMIT, base()) == canonical_bytes(1, COMMIT, with_extra)


def test_publish_decision():
    a = canonical_bytes(1, COMMIT, base())
    assert publish_decision(None, a) == "create"
    assert publish_decision(a, a) == "reuse"
    assert publish_decision(a, canonical_bytes(1, COMMIT, shard_set(1, 2, 3, 4, 5))) == "generation_collision"


def test_generation_name_shape():
    name = generation_name(COMMIT, "deadbeef")
    assert name == "gen-76dfda3dbbe3-deadbeef"
    assert len(name.split("-")) == 3


def test_malformed_inputs_rejected():
    with pytest.raises(ValueError):
        generation_name("not-a-sha", "deadbeef")
    with pytest.raises(ValueError):
        generation_name(COMMIT, "zzzzzzzz")
