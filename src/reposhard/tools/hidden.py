"""reposhard_hidden_coupling (blueprint 7.2, 9.4; min_weight of 9.2).

Rows: the CO_CHANGED_WITH neighbours of the file, filtered by min_weight,
ordered weight descending then path ascending, capped at 50 rows. Stored
edges already satisfy the count floor of 3 (7.2).
"""

import os

from reposhard import args as argmod
from reposhard.envelope import error, success
from reposhard.generation import shard_sha256
from reposhard.query_budget import QueryTimeout
from reposhard.readpath import ReadFailure, open_current
from reposhard.snapshot import Snapshot

HIDDEN_STATEMENT = (
    "MATCH (f:File {path: $path})-[r:CO_CHANGED_WITH]-(o:File) "
    "WHERE r.weight >= $min_weight "
    "RETURN o.path AS path, r.count AS count, r.weight AS weight, "
    "o.churn_score AS churn_score, o.exists_at_head AS exists_at_head "
    "ORDER BY weight DESC, path ASC LIMIT 51"
)

FILE_EXISTS = "MATCH (f:File {path: $path}) RETURN f.path AS path LIMIT 1"


def reposhard_hidden_coupling(out_dir, file_path, min_weight=None):
    try:
        valid = argmod.validate_hidden(file_path, min_weight)
    except argmod.ArgumentError as exc:
        return error(exc.code)
    try:
        handle = open_current(out_dir)
    except ReadFailure as exc:
        return error(exc.code)
    try:
        with Snapshot(handle) as snap:
            exists = snap.execute("evolution.rl", FILE_EXISTS, {"path": valid["file_path"]})
            if not exists:
                snap.recheck()
                sha = shard_sha256(os.path.join(handle.gen_dir, "evolution.rl"))
                opened = {"name": "evolution.rl", "sha256": sha, "generation": handle.generation}
                return error("unknown_file", shard=opened)
            rows = [dict(r) for r in snap.execute(
                "evolution.rl", HIDDEN_STATEMENT,
                {"path": valid["file_path"], "min_weight": valid["min_weight"]})]
            # the statement fetches one row past the cap so the truncated flag
            # is exact: 51 matching rows means rows were cut (9.4, 9.5)
            truncated = len(rows) > 50
            rows = rows[:50]
            snap.recheck()
        sha = shard_sha256(os.path.join(handle.gen_dir, "evolution.rl"))
        return success(rows, "evolution.rl", sha, handle.generation, truncated=truncated)
    except ReadFailure as exc:
        return error(exc.code)
    except QueryTimeout:
        return error("query_timeout")
    finally:
        handle.close()
