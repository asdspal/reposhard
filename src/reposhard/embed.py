"""Deterministic feature-hashed module embeddings (M7.5, R-026; OD-003 item 10).

SHA-256 of the UTF-8 bytes of token unigrams and bigrams, hashed into 256
dimensions (first four digest bytes little-endian pick the dimension, the low
bit of the fifth byte picks the sign), L2 normalized. No network, no key, no
randomness: identical input bytes give identical output on every platform.
"""
import hashlib
import math
import struct

DIMS = 256


def embed(text):
    """The 256-dimensional unit vector of one summary text."""
    tokens = text.split()
    grams = list(tokens) + [f"{a} {b}" for a, b in zip(tokens, tokens[1:])]
    vec = [0.0] * DIMS
    for gram in grams:
        digest = hashlib.sha256(gram.encode("utf-8")).digest()
        dim = struct.unpack("<I", digest[:4])[0] % DIMS
        vec[dim] += 1.0 if digest[4] & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]
