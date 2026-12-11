"""reposhard_blast_radius (blueprint 7.0a, 9.4; OD-003 items 1, 3, 5; OD-004 item 3).

Rows: caller (CALLS frontier), import (IMPORTS frontier), test (TESTED_BY of
the seed only). Total ordering: depth, relation rank (CALLS 1, IMPORTS 2,
TESTED_BY 3), file, sort line, sort column, signature, node_id; deduplicated
by every returned field before the sort; the 100-row cap applies after it.
"""

import os

from reposhard import args as argmod
from reposhard.envelope import error, success
from reposhard.generation import shard_sha256
from reposhard.query_budget import QueryTimeout
from reposhard.readpath import ReadFailure, open_current
from reposhard.snapshot import Snapshot
from reposhard.statements import STATEMENTS
from reposhard.tools.frontier import expand

RANK = {"caller": 1, "import": 2, "test": 3}
RESPONSE_ROW_CAP = 100


def parse_symbol_id(sid):
    """(path, qualified_name) out of the 7.3 grammar for the candidates statement."""
    parts = sid[3:].split(":") if sid.startswith("py:") else []
    if len(parts) < 4:
        return sid, sid
    return ":".join(parts[:-3]), parts[-3]


def caller_rows(snap, seed, depth):
    rows, truncated, _dist = expand(snap, "deps.rl", "calls", seed, depth)
    out = []
    for d, _rel, src, line, col, _stmt, _target in rows:
        decl = snap.execute("deps.rl", STATEMENTS["decl"], {"cid": src})
        if not decl:
            continue
        dl = decl[0]
        out.append({
            "relation": "caller", "file": dl["file"], "line": dl["decl_line"],
            "column": dl["decl_col"], "call_line": line, "call_column": col,
            "signature": dl["signature"], "depth": d, "node_id": src,
        })
    return out, truncated


def import_rows(snap, seed_file, depth):
    rows, truncated, _dist = expand(snap, "deps.rl", "imports", seed_file, depth)
    out = []
    for d, _rel, src, line, col, stmt, _target in rows:
        out.append({
            "relation": "import", "file": src, "line": line, "column": col,
            "call_line": None, "call_column": None, "signature": stmt,
            "depth": d, "node_id": src,
        })
    return out, truncated


def test_rows(snap, seed):
    found = snap.execute("deps.rl", STATEMENTS["tested_by"], {"sid": seed})
    out = []
    for r in found:
        test_file = r["src"].split("::", 1)[0]
        out.append({
            "relation": "test", "file": test_file, "line": r["line"],
            "column": r["col"], "call_line": None, "call_column": None,
            "signature": r["signature"], "depth": 1, "node_id": r["src"],
        })
    return out


def sort_key(row):
    if row["relation"] == "caller":
        sort_line, sort_col = row["call_line"], row["call_column"]
    else:
        sort_line, sort_col = row["line"], row["column"]
    return (row["depth"], RANK[row["relation"]], row["file"], sort_line, sort_col,
            row["signature"], row["node_id"])


def dedupe(rows):
    seen, out = set(), []
    for row in rows:
        key = tuple((k, row[k]) for k in sorted(row))
        if key not in seen:
            seen.add(key)
            out.append(row)
    return out


def reposhard_blast_radius(out_dir, symbol_id, depth=None):
    try:
        valid = argmod.validate_blast(symbol_id, depth)
    except argmod.ArgumentError as exc:
        return error(exc.code)
    sid = valid["symbol_id"]
    try:
        handle = open_current(out_dir)
    except ReadFailure as exc:
        return error(exc.code)
    try:
        with Snapshot(handle) as snap:
            seed = snap.execute("deps.rl", STATEMENTS["seed_symbol"], {"sid": sid})
            if not seed:
                qpath, qname = parse_symbol_id(sid)
                cands = snap.execute("deps.rl", STATEMENTS["candidates"],
                                     {"qname": qname, "path": qpath})
                snap.recheck()
                sha = shard_sha256(os.path.join(handle.gen_dir, "deps.rl"))
                opened = {"name": "deps.rl", "sha256": sha, "generation": handle.generation}
                return error("unknown_symbol",
                             candidates=[c["id"] for c in cands][:5], shard=opened)
            rows = []
            truncated = False
            seed_file_rows = snap.execute("deps.rl", STATEMENTS["seed_file"], {"sid": sid})
            callers, ctrunc = caller_rows(snap, sid, valid["depth"])
            rows.extend(callers)
            truncated = truncated or ctrunc
            if seed_file_rows:
                imports, itrunc = import_rows(snap, seed_file_rows[0]["path"], valid["depth"])
                rows.extend(imports)
                truncated = truncated or itrunc
            rows.extend(test_rows(snap, sid))
            rows = dedupe(rows)
            rows.sort(key=sort_key)
            if len(rows) > RESPONSE_ROW_CAP:
                truncated = True
            rows = rows[:RESPONSE_ROW_CAP]
            snap.recheck()
        sha = shard_sha256(os.path.join(handle.gen_dir, "deps.rl"))
        return success(rows, "deps.rl", sha, handle.generation, truncated=truncated)
    except ReadFailure as exc:
        return error(exc.code)
    except QueryTimeout:
        return error("query_timeout")
    finally:
        handle.close()
