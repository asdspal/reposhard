"""Exact blast_radius and candidate statements of blueprint section 9.4 (OD-005 item 1).

Both spike probes import this module, so the text that is timed (S-15) and the text
that is checked against hand-computed rows (S-17) are the same string.

LIMIT rules (OD-005 item 1): LIMIT 1 on seed lookups, LIMIT 10 on the candidate lookup,
LIMIT 100 at the end of every frontier-expansion and tested_by statement, after its
deterministic ORDER BY. A frontier node is expanded in ascending node-ID order. Each
expansion returns at most 100 rows; reaching 100 marks that frontier as truncated.
"""

STATEMENTS = {
    "seed_symbol": ("MATCH (s:Symbol {id: $sid}) "
                    "RETURN s.id AS id LIMIT 1"),
    "seed_file": ("MATCH (s:Symbol {id: $sid})-[:DEFINED_IN]->(f:File) "
                  "RETURN f.path AS path LIMIT 1"),
    "calls_into": ("MATCH (c:Symbol)-[r:CALLS]->(x:Symbol {id: $xid}) "
                   "RETURN c.id AS src, r.line AS line, r.column AS col, "
                   "x.id AS target ORDER BY src, line, col LIMIT 100"),
    "imports_into": ("MATCH (i:File)-[r:IMPORTS]->(x:File {path: $xpath}) "
                     "RETURN i.path AS src, r.line AS line, r.column AS col, "
                     "r.statement AS statement, x.path AS target "
                     "ORDER BY src, line, col, statement LIMIT 100"),
    "decl": ("MATCH (c:Symbol {id: $cid})-[:DEFINED_IN]->(f:File) "
             "RETURN f.path AS file, c.start_line AS decl_line, "
             "c.start_column AS decl_col, c.signature AS signature LIMIT 1"),
    "tested_by": ("MATCH (s:Symbol {id: $sid})-[:TESTED_BY]->(t:Test) "
                  "RETURN t.id AS src, t.start_line AS line, t.start_column AS col, "
                  "t.signature AS signature ORDER BY src LIMIT 100"),
    "candidates": ("MATCH (s:Symbol)-[:DEFINED_IN]->(f:File) "
                   "WHERE s.name = $qname OR f.path = $path "
                   "RETURN s.id AS id, "
                   "CASE WHEN s.name = $qname THEN 0 ELSE 1 END AS match_class "
                   "ORDER BY match_class, id LIMIT 10"),
}

FRONTIER_CAP = 100
RESPONSE_ROW_CAP = 100


def run(cur, name, params):
    """Run one named statement and return its rows as dicts."""
    cur.execute(STATEMENTS[name], params)
    return cur.fetchall()


def expand(cur, relation, seed_node, depth):
    """Breadth-first frontier expansion (9.4 steps 2 to 4).

    relation is "calls" (seed is a Symbol id; one-hop statement calls_into) or
    "imports" (seed is a File path; one-hop statement imports_into).
    Returns (rows, truncated). Each row is (depth, relation_name, src, line, col,
    statement_or_none, target). Rows come only from the one-hop result of an expanded node.
    """
    one_hop = "calls_into" if relation == "calls" else "imports_into"
    key = "xid" if relation == "calls" else "xpath"
    frontier, dist, rows, truncated = [seed_node], {seed_node: 0}, [], False
    for d in range(depth):
        nxt = []
        for x in sorted(frontier):
            found = run(cur, one_hop, {key: x})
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
