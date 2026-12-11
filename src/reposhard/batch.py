"""Batch units (OD-003 item 4, blueprint 7.4).

A unit closes at 64 commits or 10000 AST nodes, whichever comes first. RSS
and elapsed time are checked before each unit is added; over the budget the
unit is not added and the indexer returns resource_limit.
"""

import time

from reposhard.errors import ResourceLimit

MAX_UNIT_COMMITS = 64
MAX_UNIT_AST_NODES = 10000


class BatchUnit:
    """One accumulation unit of parse work."""

    def __init__(self):
        self.commits = 0
        self.ast_nodes = 0
        self.items = []
        self.closed = False

    def can_accept(self, commits, ast_nodes):
        if self.closed:
            return False
        return not (
            self.items
            and (self.commits + commits > MAX_UNIT_COMMITS
                 or self.ast_nodes + ast_nodes > MAX_UNIT_AST_NODES)
        )

    def add(self, commits, ast_nodes, item):
        if not self.can_accept(commits, ast_nodes):
            return False
        self.commits += commits
        self.ast_nodes += ast_nodes
        self.items.append(item)
        if self.commits >= MAX_UNIT_COMMITS or self.ast_nodes >= MAX_UNIT_AST_NODES:
            self.closed = True
        return True


def _rss_bytes():
    try:
        import resource
        # ru_maxrss is a high-water mark in KiB on Linux
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    except (ImportError, AttributeError):
        return 0


def check_budget(rss_limit, elapsed_limit, start):
    """Raise ResourceLimit when the RSS or elapsed budget is already spent."""
    if _rss_bytes() > rss_limit:
        raise ResourceLimit(f"peak RSS above {rss_limit}")
    if time.monotonic() - start > elapsed_limit:
        raise ResourceLimit(f"elapsed time above {elapsed_limit}")


def units_for(items, rss_limit=2 * 1024**3, elapsed_limit=1800, start=None):
    """Close items into batch units, checking the budget before each unit."""
    if start is None:
        start = time.monotonic()
    units = []
    current = BatchUnit()
    for commits, ast_nodes, item in items:
        check_budget(rss_limit, elapsed_limit, start)
        if not current.can_accept(commits, ast_nodes):
            units.append(current)
            current = BatchUnit()
        if not current.add(commits, ast_nodes, item):
            raise ResourceLimit("a single item exceeds the batch unit budget")
    if current.items:
        units.append(current)
    return units
