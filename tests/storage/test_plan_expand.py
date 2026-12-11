"""Acceptance test for M0.3: EXPLAIN plan of a traversal shows Expand.

The calls_into statement text is copied unchanged from
1_blueprint/spikes/reposhard_statements.py. Positive control: calls_into shows
Expand. Negative control: a property-only lookup on Symbol.id does not.
"""

import os

from reposhard.plancheck import plan_operators
from reposhard.store import close_store, open_store

CALLS_INTO = ("MATCH (c:Symbol)-[r:CALLS]->(x:Symbol {id: $xid}) "
              "RETURN c.id AS src, r.line AS line, r.column AS col, "
              "x.id AS target ORDER BY src, line, col LIMIT 100")
PROPERTY_LOOKUP = "MATCH (s:Symbol {id: $sid}) RETURN s.id AS id LIMIT 1"


def _graph(db):
    db.execute("CREATE (:Symbol {id: 'py:pkg/a.py:fa:function:aaaa0001', name: 'fa'})")
    db.execute("CREATE (:Symbol {id: 'py:pkg/b.py:fb:function:bbbb0002', name: 'fb'})")
    db.execute(
        "MATCH (a:Symbol {name: 'fa'}), (b:Symbol {name: 'fb'}) "
        "CREATE (a)-[:CALLS {line: 3, column: 5}]->(b)"
    )


def test_calls_into_shows_expand(tmp_path):
    path = os.path.join(str(tmp_path), "plan.rl")
    db = open_store(path, read_only=False)
    _graph(db)
    ops = plan_operators(db, CALLS_INTO, {"xid": "py:pkg/b.py:fb:function:bbbb0002"})
    close_store(db)
    assert "Expand" in ops


def test_property_lookup_has_no_expand(tmp_path):
    path = os.path.join(str(tmp_path), "plan.rl")
    db = open_store(path, read_only=False)
    _graph(db)
    ops = plan_operators(db, PROPERTY_LOOKUP, {"sid": "py:pkg/a.py:fa:function:aaaa0001"})
    close_store(db)
    assert "Expand" not in ops
