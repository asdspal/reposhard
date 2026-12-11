"""Acceptance test for deterministic feature-hashed module embeddings (M7.5, R-026)."""
import hashlib
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

DIMS = 256


def hand_vector(text):
    """Independent hand computation: SHA-256 of UTF-8 token unigrams and bigrams.

    Token n-gram hashed to a dimension by the first 4 digest bytes; sign by bit
    of the 5th byte; unit-normalized. Written without the implementation.
    """
    tokens = text.split()
    grams = list(tokens) + [f"{a} {b}" for a, b in zip(tokens, tokens[1:])]
    vec = [0.0] * DIMS
    for gram in grams:
        digest = hashlib.sha256(gram.encode("utf-8")).digest()
        dim = struct.unpack("<I", digest[:4])[0] % DIMS
        vec[dim] += 1.0 if digest[4] & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm else vec


def test_hand_vectors_match():
    from reposhard.embed import embed
    for text in ("http sessions persistence", "cookie jar handling"):
        vec = embed(text)
        want = hand_vector(text)
        assert len(vec) == DIMS
        for got, exp in zip(vec, want):
            assert abs(got - exp) < 1e-9, (got, exp)


def test_deterministic_and_unit_length():
    from reposhard.embed import embed
    text = "session cookies and redirects"
    a = embed(text)
    b = embed(text)
    assert a == b, "repeated calls must give identical values"
    norm = math.sqrt(sum(v * v for v in a))
    assert abs(norm - 1.0) < 1e-9, norm
    # empty text gives the zero vector, not a crash
    assert embed("") == [0.0] * DIMS
