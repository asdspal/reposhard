"""M4.6: statement timeout and the per-call budget (NFR-15, D-037, S-11).

A heavy cross product ends at the budget with query_timeout and the
connection stays usable. statement_timeout is in seconds in relate-db 1.6.0.
"""
import time

import pytest

from reposhard.query_budget import (
    STATEMENT_BUDGET_S,
    QueryTimeout,
    execute_with_budget,
    open_budget_connection,
)

HEAVY = "MATCH (a:N), (b:N), (c:N) WHERE a.i + b.i + c.i = -1 RETURN count(*) AS n"


@pytest.fixture(scope="module")
def conn():
    connection = open_budget_connection(":memory:")
    cur = connection.cursor()
    cur.execute("UNWIND range(1, 3000) AS i CREATE (:N {i: i})")
    connection.commit()
    yield connection
    connection.close()


def test_statement_budget_is_five_seconds():
    assert STATEMENT_BUDGET_S == 5.0


def test_connection_has_the_timeout_set(conn):
    assert conn.statement_timeout == STATEMENT_BUDGET_S


def test_heavy_query_returns_query_timeout(conn):
    start = time.monotonic()
    with pytest.raises(QueryTimeout):
        execute_with_budget(conn, HEAVY)
    elapsed = time.monotonic() - start
    assert elapsed < 3 * STATEMENT_BUDGET_S, elapsed


def test_connection_usable_after_timeout(conn):
    try:
        execute_with_budget(conn, HEAVY)
    except QueryTimeout:
        pass
    rows = execute_with_budget(conn, "MATCH (n:N) WHERE n.i <= 3 RETURN count(*) AS n")
    assert rows[0]["n"] == 3
