"""Acceptance test for M0.2: single-file store round trip.

Counts come from 1_blueprint/spikes/relate_single_file_probe.py (S-1 PASS):
12000 nodes, 16000 edges, reopened with equal counts.
"""

import os

from reposhard.store import close_store, count_nodes_edges, open_store

N_MODULES = 2000
APIS_PER_MODULE = 5
DEPS_PER_MODULE = 3
EXPECTED_NODES = N_MODULES + N_MODULES * APIS_PER_MODULE
EXPECTED_EDGES = N_MODULES * APIS_PER_MODULE + N_MODULES * DEPS_PER_MODULE


def _populate(db):
    rows = [
        {"path": f"pkg/mod_{i}.py", "summary": f"module {i} summary", "loc": 40 + i % 300}
        for i in range(N_MODULES)
    ]
    db.execute(
        "UNWIND $rows AS r CREATE (:Module {path: r.path, summary: r.summary, loc: r.loc})",
        {"rows": rows},
    )
    api_rows = [
        {"mod": f"pkg/mod_{i}.py", "name": f"f_{i}_{k}", "sig": f"f_{i}_{k}(x: int) -> int"}
        for i in range(N_MODULES)
        for k in range(APIS_PER_MODULE)
    ]
    db.execute(
        "UNWIND $rows AS r MATCH (m:Module {path: r.mod}) "
        "CREATE (m)-[:EXPOSES]->(:PublicAPI {name: r.name, signature: r.sig})",
        {"rows": api_rows},
    )
    dep_rows = [
        {"a": f"pkg/mod_{i}.py", "b": f"pkg/mod_{(i * 7 + d + 1) % N_MODULES}.py", "w": 1 + d}
        for i in range(N_MODULES)
        for d in range(DEPS_PER_MODULE)
    ]
    db.execute(
        "UNWIND $rows AS r MATCH (a:Module {path: r.a}), (b:Module {path: r.b}) "
        "CREATE (a)-[:DEPENDS_ON {weight: r.w}]->(b)",
        {"rows": dep_rows},
    )


def test_round_trip(tmp_path):
    path = os.path.join(str(tmp_path), "skeleton.rl")
    if os.path.exists(path):
        os.remove(path)
    db = open_store(path, read_only=False)
    _populate(db)
    n1, e1 = count_nodes_edges(db)
    close_store(db)

    db2 = open_store(path, read_only=False)
    n2, e2 = count_nodes_edges(db2)
    close_store(db2)

    assert (n1, e1) == (EXPECTED_NODES, EXPECTED_EDGES)
    assert (n2, e2) == (n1, e1)


def test_read_only_reopen(tmp_path):
    path = os.path.join(str(tmp_path), "skeleton.rl")
    db = open_store(path, read_only=False)
    _populate(db)
    close_store(db)
    db2 = open_store(path, read_only=True)
    n2, e2 = count_nodes_edges(db2)
    close_store(db2)
    assert (n2, e2) == (EXPECTED_NODES, EXPECTED_EDGES)
