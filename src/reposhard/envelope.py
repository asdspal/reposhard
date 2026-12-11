"""Tool envelope shapes (blueprint 9.1, 9.3, 9.6).

Success and error share the shard field. Argument errors never set truncated
and return no rows. The fix hints are the catalogue text of 9.6.
"""

FIX = {
    "bad_argument": "state the expected type",
    "empty_query": "give at least one word",
    "bad_k": "use k from 1 to 20",
    "bad_depth": "use depth from 1 to 3",
    "bad_min_weight": "use a value from 0.0 to 1.0",
    "unknown_symbol": "run reposhard_orient with the name; candidates are listed",
    "unknown_file": "check the repository relative path",
    "path_outside_repo": "use a repository relative path",
    "no_current_generation": "run reposhard index",
    "generation_missing": "run reposhard index",
    "manifest_missing": "run reposhard index",
    "generation_mismatch": "run reposhard index",
    "shard_missing": "run reposhard index",
    "generation_changed": "retry the call after the indexer finishes",
    "shard_tampered": "rerun reposhard index; do not edit shard files",
    "vector_disabled": "rerun reposhard index with --vector",
    "query_timeout": "narrow the request",
}

NULL_SHARD = {"name": None, "sha256": None, "generation": None}


def _guard(rows):
    """No source body reaches a tool response (OD-014 item 3)."""
    from reposhard.bodyguard import assert_no_body

    strings = []
    for row in rows:
        if isinstance(row, dict):
            strings.extend(v for v in row.values() if isinstance(v, str))
    if strings:
        assert_no_body(strings)


def success(rows, shard_name, sha256, generation, truncated=False):
    # every success envelope passes through bounds.fit_success, so no caller
    # can return an unbounded envelope (findings-implementation-7 item 3)
    from reposhard import bounds

    _guard(rows)
    env = {
        "ok": True,
        "truncated": truncated,
        "count": len(rows),
        "rows": rows,
        "shard": {"name": shard_name, "sha256": sha256, "generation": generation},
    }
    return bounds.fit_success(env)


def error(code, candidates=None, shard=None):
    from reposhard import bounds

    env = {
        "ok": False,
        "truncated": False,
        "error": {
            "code": code,
            "fix": FIX.get(code, ""),
            "candidates": candidates if candidates is not None else [],
        },
        "shard": shard if shard is not None else dict(NULL_SHARD),
    }
    return bounds.fit_error(env)
