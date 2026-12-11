"""Single-file Relate store helpers (M0.2)."""

import relate


def open_store(path, read_only=False):
    """Open the shard store at path. Missing stores are created unless read_only."""
    return relate.connect(path, read_only=read_only)


def close_store(conn):
    """Close an open store connection."""
    conn.close()


def count_nodes_edges(conn):
    """Return (node_count, edge_count) for the whole store."""
    nodes = next(iter(conn.execute("MATCH (n) RETURN count(n) AS c")))["c"]
    edges = next(iter(conn.execute("MATCH ()-[r]->() RETURN count(r) AS c")))["c"]
    return nodes, edges
