"""Evolution shard writer (M1.8, blueprint 7.0 and 7.2).

File {path, churn_score, exists_at_head}; CO_CHANGED_WITH {count, weight} only
when count is 3 or more. Pairs are unordered and stored once, in sorted order.
"""

import os

from reposhard.cochange import churn, cochange_counts, weight
from reposhard.store import close_store, open_store

COUNT_FLOOR = 3


def write_evolution_shard(path, included, head_paths):
    """Write evolution.rl at path from the included commit file-sets."""
    from reposhard.bodyguard import assert_no_body

    all_paths = sorted({p for files in included for p in files} | set(head_paths))
    assert_no_body(all_paths)
    if os.path.exists(path):
        os.remove(path)
    ch = churn(included)
    pair_counts = cochange_counts(included)

    db = open_store(path, read_only=False)
    rows = [
        {"path": p, "churn": ch[p], "exists": p in head_paths}
        for p in sorted(ch)
    ]
    if rows:
        db.execute(
            "UNWIND $rows AS r CREATE (:File {path: r.path, churn_score: r.churn, exists_at_head: r.exists})",
            {"rows": rows},
        )
    edge_rows = []
    for (a, b), count in sorted(pair_counts.items()):
        if count >= COUNT_FLOOR:
            edge_rows.append({
                "a": a, "b": b, "count": count,
                "weight": weight(count, ch[a], ch[b]),
            })
    for row in edge_rows:
        db.execute(
            "MATCH (a:File {path: $a}), (b:File {path: $b}) "
            "CREATE (a)-[:CO_CHANGED_WITH {count: $count, weight: $weight}]->(b)",
            row,
        )
    nodes = next(iter(db.execute("MATCH (n) RETURN count(n) AS c")))["c"]
    edges = next(iter(db.execute("MATCH ()-[r]->() RETURN count(r) AS c")))["c"]
    close_store(db)
    return nodes, edges
