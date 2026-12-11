"""Statement timeout and the per-call budget (NFR-15; D-037).

Every query connection carries statement_timeout = 5.0 seconds (the unit
is seconds in relate-db 1.6.0, S-11 MEASURED). A statement cancelled by the
engine raises QueryTimeout here and surfaces as the query_timeout envelope
code at the tool boundary (9.6).
"""
import time

import relate

STATEMENT_BUDGET_S = 5.0
CALL_BUDGET_MS = 5000


class QueryTimeout(Exception):
    """The engine cancelled a statement at the budget."""


def open_budget_connection(path):
    """Open one connection with the 5.0 s statement timeout set."""
    conn = relate.connect(path, read_only=not str(path).endswith(":memory:") and path != ":memory:")
    conn.statement_timeout = STATEMENT_BUDGET_S
    return conn


def is_timeout_error(exc):
    return "timed out" in str(exc).lower()


def execute_with_budget(conn, statement, params=None):
    """Run one statement; engine cancellation becomes QueryTimeout.

    The per-call wall-clock budget across statements is enforced by the
    caller through CallBudget.
    """
    cur = conn.cursor()
    try:
        cur.execute(statement, params or {})
    except Exception as exc:
        if is_timeout_error(exc):
            raise QueryTimeout(str(exc)[:200])
        raise
    return cur.fetchall()


import contextvars

_BUDGET_OVERRIDE = contextvars.ContextVar("reposhard_budget_override", default=None)


def current_budget_ms():
    override = _BUDGET_OVERRIDE.get()
    return override if override is not None else CALL_BUDGET_MS


class budget_override:
    """Test seam: pin the per-call budget for the wrapped block."""

    def __init__(self, ms):
        self.ms = ms

    def __enter__(self):
        self._token = _BUDGET_OVERRIDE.set(self.ms)

    def __exit__(self, *exc):
        _BUDGET_OVERRIDE.reset(self._token)


class CallBudget:
    """The 5000 ms per-call budget across the statements of one tool call."""

    def __init__(self, budget_ms=CALL_BUDGET_MS):
        self.deadline = time.monotonic() + budget_ms / 1000.0

    def check(self):
        if time.monotonic() > self.deadline:
            raise QueryTimeout(f"per-call budget of {CALL_BUDGET_MS} ms exhausted")
