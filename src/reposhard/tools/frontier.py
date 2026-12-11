"""Breadth-first frontier expansion over stored relationships (blueprint 9.4
steps 2-4, OD-004 item 3, OD-005 item 1; ported from the S-17 probe).

Rows come only from the one-hop statement of an expanded node; each node is
expanded once at its shortest distance in ascending node-ID order. At most
1000 expansions per call (D-038). M3.8 adds the truncated-flag tests
(OD-012 item 5); the flag itself is computed here.
"""

from reposhard.statements import FRONTIER_CAP, STATEMENTS

MAX_EXPANSIONS = 1000  # D-038


def run_statement(snap, shard, name, params):
    return snap.execute(shard, STATEMENTS[name], params)


def expand(snap, shard, relation, seed_node, depth):
    """Returns (rows, truncated, dist). Each row is
    (depth, relation, src, line, col, statement_or_none, target)."""
    one_hop = "calls_into" if relation == "calls" else "imports_into"
    key = "xid" if relation == "calls" else "xpath"
    frontier, dist, rows, truncated = [seed_node], {seed_node: 0}, [], False
    expansions = 0
    for d in range(depth):
        nxt = []
        for x in sorted(frontier):
            if expansions >= MAX_EXPANSIONS:
                truncated = True
                break
            expansions += 1
            found = run_statement(snap, shard, one_hop, {key: x})
            if len(found) >= FRONTIER_CAP:
                truncated = True
            for r in found:
                stmt = r.get("statement") if relation == "imports" else None
                rows.append((d + 1, relation, r["src"], r["line"], r["col"], stmt, r["target"]))
                if r["src"] not in dist:
                    dist[r["src"]] = d + 1
                    nxt.append(r["src"])
        frontier = nxt
    return rows, truncated, dist
