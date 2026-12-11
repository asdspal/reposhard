"""Acceptance test for M0.4: the four range indexes.

After apply_indexes the seed and candidate statements raise no MissingIndex
notification. Index names per OD-003 item 6 and the spike remedies in
1_blueprint/spikes/explain_expand_results.txt.
"""

import os

from reposhard.schema import apply_indexes
from reposhard.store import close_store, open_store

SEED_SYMBOL = "MATCH (s:Symbol {id: $sid}) RETURN s.id AS id LIMIT 1"
CANDIDATES = ("MATCH (s:Symbol)-[:DEFINED_IN]->(f:File) "
              "WHERE s.name = $qname OR f.path = $path "
              "RETURN s.id AS id, "
              "CASE WHEN s.name = $qname THEN 0 ELSE 1 END AS match_class "
              "ORDER BY match_class, id LIMIT 10")
MODULE_PATH = "MATCH (m:Module {path: $p}) RETURN m.path AS path LIMIT 1"
API_NAME = ("MATCH (a:PublicAPI {name: $n}) RETURN a.name AS name LIMIT 1")


def _notifications(conn, statement, params):
    cur = conn.cursor()
    cur.execute(statement, params)
    summary = cur.consume()
    return [str(n) for n in summary.notifications]


def _missing_index(notifications):
    return [n for n in notifications if "MissingIndex" in n]


def _graph(db):
    db.execute("CREATE (:Symbol {id: 'py:pkg/a.py:fa:function:aaaa0001', name: 'fa'})")
    db.execute("CREATE (:File {path: 'pkg/a.py'})")
    db.execute("CREATE (:Module {path: 'pkg/a.py', summary: 'alpha'})")
    db.execute("CREATE (:PublicAPI {name: 'fa', signature: 'fa()'})")
    db.execute(
        "MATCH (s:Symbol {name: 'fa'}), (f:File {path: 'pkg/a.py'}) "
        "CREATE (s)-[:DEFINED_IN]->(f)"
    )


def test_no_missing_index_after_apply(tmp_path):
    path = os.path.join(str(tmp_path), "idx.rl")
    db = open_store(path, read_only=False)
    _graph(db)
    apply_indexes(db)
    apply_indexes(db)  # statements are safe to repeat
    for statement, params in [
        (SEED_SYMBOL, {"sid": "py:pkg/a.py:fa:function:aaaa0001"}),
        (CANDIDATES, {"qname": "fa", "path": "pkg/a.py"}),
        (MODULE_PATH, {"p": "pkg/a.py"}),
        (API_NAME, {"n": "fa"}),
    ]:
        notes = _notifications(db, statement, params)
        assert not _missing_index(notes), notes
    close_store(db)
