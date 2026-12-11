"""Acceptance test for M1.8: evolution.rl with File nodes and CO_CHANGED_WITH edges.

Hand computation for the git fixture (tests/git/fixture_repo.py):
included commits touch a.py (churn 5), lib/b.py (4), c.py (3), side.txt (1),
main.txt (1) and the 50 mid/g*.txt files (1 each) = 55 File nodes.
c.py has exists_at_head false; the others true.
Only the pair (a.py, lib/b.py) reaches count 3 or more (count 4, weight 1.0):
exactly 1 CO_CHANGED_WITH edge. The 51-file bulk commit is excluded.
"""

import json
import subprocess
import sys
from pathlib import Path

import relate

from reposhard.evolution import write_evolution_shard
from reposhard.git_history import head_files, read_history
from tests.git.fixture_repo import build_fixture_repo

ROOT = Path(__file__).resolve().parent.parent.parent


def _read(db, query):
    return list(db.execute(query))


def test_evolution_shard_counts(tmp_path):
    repo = build_fixture_repo(tmp_path / "fixture")
    _, included, _ = read_history(repo)
    path = str(tmp_path / "evolution.rl")
    write_evolution_shard(path, included, head_files(repo))

    db = relate.connect(path, read_only=True)
    nodes = next(iter(db.execute("MATCH (f:File) RETURN count(f) AS c")))["c"]
    edges = next(iter(db.execute("MATCH ()-[r:CO_CHANGED_WITH]->() RETURN count(r) AS c")))["c"]
    churn_a = list(db.execute("MATCH (f:File {path: 'a.py'}) RETURN f.churn_score AS c, f.exists_at_head AS e"))
    churn_c = list(db.execute("MATCH (f:File {path: 'c.py'}) RETURN f.churn_score AS c, f.exists_at_head AS e"))
    edge_rows = list(db.execute(
        "MATCH (a:File)-[r:CO_CHANGED_WITH]->(b:File) "
        "RETURN a.path AS a, b.path AS b, r.count AS count, r.weight AS weight"))
    db.close()

    assert nodes == 55, nodes
    assert edges == 1, edges
    assert churn_a == [{"c": 5, "e": True}]
    assert churn_c == [{"c": 3, "e": False}]
    row = edge_rows[0]
    assert {row["a"], row["b"]} == {"a.py", "lib/b.py"}
    assert row["count"] == 4
    assert row["weight"] == 1.0

    # reopen in a second connection: counts equal
    db = relate.connect(path, read_only=True)
    nodes2 = next(iter(db.execute("MATCH (n) RETURN count(n) AS c")))["c"]
    db.close()
    assert nodes2 == 55


def test_cli_index_writes_evolution(tmp_path):
    target = tmp_path / "tiny"
    subprocess.run(
        ["sh", str(ROOT / "scripts" / "isolated_fixture.sh"),
         str(ROOT / "tests" / "fixtures" / "tiny"), str(target)],
        check=True,
        capture_output=True,
    )
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(target), "--out", str(out)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    generation = (out / "current").read_text().strip()
    gen = out / "generations" / generation
    db = relate.connect(str(gen / "evolution.rl"), read_only=True)
    file_nodes = list(db.execute("MATCH (f:File) RETURN f.path AS p, f.churn_score AS c ORDER BY p"))
    db.close()
    paths = {row["p"] for row in file_nodes}
    assert "pkg/mod.py" in paths
    assert all(row["c"] == 1 for row in file_nodes)  # one single included commit
    manifest = json.loads((gen / "manifest.json").read_text())
    assert manifest["shards"]["evolution.rl"]["nodes"] == len(file_nodes)
