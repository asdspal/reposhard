"""Vector index modes (M7.6, R-026; OD-003 item 10; S-14 spike DDL).

Off by default: indexing stores no embedding, no counter file, nothing; search
returns vector_disabled. On (--vector): each Module row of the skeleton shard
carries its summary embedding as a FLOAT32 vector property and the shard holds
one cosine vector index; search embeds the query with the same deterministic
hashing and asks db.index.vector.queryNodes for the nearest modules.
"""

from reposhard.embed import DIMS, embed

INDEX_NAME = "mod_emb"


def vector_literal(vec):
    """The Cypher vector literal text of one embedding."""
    inner = ", ".join(repr(v) for v in vec)
    return f"vector([{inner}], {DIMS}, FLOAT32)"


def write_embeddings(db, rows):
    """Store each module summary's embedding and build the vector index (S-14)."""
    for row in rows:
        vec = embed(row["summary"])
        db.execute(
            "MATCH (m:Module {path: $path}) SET m.emb = " + vector_literal(vec),
            {"path": row["path"]},
        )
    if rows:
        db.execute(
            f"CREATE VECTOR INDEX {INDEX_NAME} FOR (n:Module) ON (n.emb) OPTIONS "
            "{indexConfig: {`vector.dimensions`: " + str(DIMS) + ", "
            "`vector.similarity_function`: 'cosine'}}"
        )


def has_embeddings(db):
    """True when at least one Module carries an embedding."""
    rows = db.execute("MATCH (m:Module) WHERE m.emb IS NOT NULL RETURN count(m) AS c")
    return next(iter(rows))["c"] > 0


def search_modules(db, query, k):
    """The k nearest modules of one query text through the vector index."""
    vec = embed(query)
    statement = (
        f"CALL db.index.vector.queryNodes('{INDEX_NAME}', {int(k)}, " + vector_literal(vec) + ") "
        "YIELD node, score RETURN node.path AS path, score AS score"
    )
    return [{"path": row["path"], "score": row["score"]} for row in db.execute(statement)]
