"""Argument boundaries (blueprint 9.2; OD-001 errors, not clamps).

Wrong types raise InvalidParams, carried as JSON-RPC -32602 (OD-006 Q-103);
the bad_argument envelope code is removed. In-type boundary breaches raise
ArgumentError with the one catalogue code. Over-length fields raise
ArgumentTooLong (-> -32602 data reason argument_too_long, 9.6).
"""


class InvalidParams(Exception):
    """Wrong-type argument: JSON-RPC -32602 invalid params at the protocol layer."""


class ArgumentTooLong(Exception):
    def __init__(self, field, limit):
        super().__init__(f"{field} over {limit} characters")
        self.field = field
        self.limit = limit


class ArgumentError(Exception):
    """An in-type boundary breach: one envelope code of blueprint 9.2/9.6."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _int(value, code):
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidParams(f"expected integer, got {type(value).__name__}")
    return value


def _str(value, field, limit):
    if not isinstance(value, str):
        raise InvalidParams(f"expected string, got {type(value).__name__}")
    if len(value) > limit:
        raise ArgumentTooLong(field, limit)
    return value


def validate_orient(query, k):
    query = _str(query, "query", 4096)
    if not query.split():
        raise ArgumentError("empty_query")
    if k is None:
        k = 5
    else:
        k = _int(k, "bad_k")
    if k < 1 or k > 20:
        raise ArgumentError("bad_k")
    return {"query": query, "k": k}


def validate_blast(symbol_id, depth):
    symbol_id = _str(symbol_id, "symbol_id", 1024)
    if not symbol_id.startswith("py:"):
        # A-304: an ID without the py: prefix returns unknown_symbol, because
        # the bad_argument envelope is removed (OD-006 Q-103)
        raise ArgumentError("unknown_symbol")
    if depth is None:
        depth = 3
    else:
        depth = _int(depth, "bad_depth")
    if depth < 1 or depth > 3:
        raise ArgumentError("bad_depth")
    return {"symbol_id": symbol_id, "depth": depth}


def validate_hidden(file_path, min_weight):
    file_path = _str(file_path, "file_path", 1024)
    parts = file_path.split("/")
    if file_path.startswith("/") or ".." in parts:
        raise ArgumentError("path_outside_repo")
    if min_weight is None:
        min_weight = 0.3
    else:
        if isinstance(min_weight, bool) or not isinstance(min_weight, (int, float)):
            raise InvalidParams(f"expected number, got {type(min_weight).__name__}")
        min_weight = float(min_weight)
    if min_weight < 0.0 or min_weight > 1.0:
        raise ArgumentError("bad_min_weight")
    return {"file_path": file_path, "min_weight": min_weight}
