"""Shard index DDL (M0.4). Names per OD-003 item 6 and the spike remedies."""

INDEX_DDL = [
    "CREATE INDEX IF NOT EXISTS relate_Module__path FOR (n:Module) ON (n.path)",
    "CREATE INDEX IF NOT EXISTS relate_File__path FOR (n:File) ON (n.path)",
    "CREATE INDEX IF NOT EXISTS relate_PublicAPI__name FOR (n:PublicAPI) ON (n.name)",
    "CREATE INDEX IF NOT EXISTS relate_Symbol__id FOR (n:Symbol) ON (n.id)",
]


def apply_indexes(conn):
    """Apply the four range indexes. Safe to repeat."""
    for ddl in INDEX_DDL:
        conn.execute(ddl)
