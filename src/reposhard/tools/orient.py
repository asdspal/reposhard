"""reposhard_orient (blueprint 7.1, 9.4; OD-003 item 14, OD-014 item 4).

Scoring per unique normalized query token t: PublicAPI.name +10, Module.path
+5, PublicAPI signature-or-file +2 (once per row), Module.summary +1. Rows
with score 0 are not returned. Order: score desc, path asc, row_kind asc,
api_kind asc (null as empty), row_id asc. Tokens: lowercase, split on any run
outside a-z0-9.
"""

import os
import re

from reposhard import args as argmod
from reposhard.envelope import error, success
from reposhard.generation import shard_sha256
from reposhard.query_budget import QueryTimeout
from reposhard.readpath import ReadFailure, open_current
from reposhard.snapshot import Snapshot

TOKEN_SPLIT = re.compile(r"[^a-z0-9]+")

ORIENT_QUERY_SHAPES = {
    "public_api": (
        "MATCH (m:Module)-[:EXPOSES]->(api:PublicAPI) "
        "RETURN m.path AS path, api.id AS row_id, api.name AS name, "
        "api.kind AS api_kind, api.signature AS signature "
        "ORDER BY row_id LIMIT 5000"
    ),
    "module": (
        "MATCH (m:Module) OPTIONAL MATCH (m)-[:EXPOSES]->(api:PublicAPI) "
        "WITH m, count(api) AS api_count "
        "RETURN m.path AS path, m.summary AS summary, api_count "
        "ORDER BY path LIMIT 5000"
    ),
}


def tokens(text):
    return {t for t in TOKEN_SPLIT.split((text or "").lower()) if t}


def score_rows(api_rows, module_rows, qtokens):
    scored = []
    for row in api_rows:
        name_t = tokens(row["name"])
        sig_t = tokens(row["signature"]) | tokens(row["path"])
        score = sum(
            (10 if t in name_t else 0) + (2 if t in sig_t else 0) for t in qtokens
        )
        if score:
            scored.append((score, {
                "row_id": row["row_id"], "row_kind": "PublicAPI",
                "api_kind": row["api_kind"], "path": row["path"],
                "name": row["name"], "signature": row["signature"],
            }))
    for row in module_rows:
        path_t = tokens(row["path"])
        summary_t = tokens(row["summary"])
        score = sum(
            (5 if t in path_t else 0) + (1 if t in summary_t else 0) for t in qtokens
        )
        if score:
            scored.append((score, {
                "row_id": "mod:" + row["path"], "row_kind": "Module",
                "api_kind": None, "path": row["path"], "summary": row["summary"],
            }))
    scored.sort(key=lambda sr: (-sr[0], sr[1]["path"], sr[1]["row_kind"],
                                sr[1]["api_kind"] or "", sr[1]["row_id"]))
    return scored


def reposhard_orient(out_dir, query, k=None):
    try:
        valid = argmod.validate_orient(query, k)
    except argmod.ArgumentError as exc:
        return error(exc.code)
    try:
        handle = open_current(out_dir)
    except ReadFailure as exc:
        return error(exc.code)
    try:
        with Snapshot(handle) as snap:
            qtokens = tokens(valid["query"])
            api_rows = snap.execute("skeleton.rl", ORIENT_QUERY_SHAPES["public_api"])
            module_rows = snap.execute("skeleton.rl", ORIENT_QUERY_SHAPES["module"])
            scored = score_rows(api_rows, module_rows, qtokens)
            cap = valid["k"]
            truncated = len(scored) > cap
            rows = []
            for score_value, row in scored[:cap]:
                row["score"] = score_value
                rows.append(row)
            snap.recheck()
            sha = shard_sha256(os.path.join(handle.gen_dir, "skeleton.rl"))
            return success(rows, "skeleton.rl", sha, handle.generation, truncated=truncated)
    except ReadFailure as exc:
        return error(exc.code)
    except QueryTimeout:
        return error("query_timeout")
    finally:
        handle.close()
