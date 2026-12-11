"""Acceptance test for the JSON-checkpoint republish of deps.rl (M7.2, R-024)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


import pytest


@pytest.mark.parametrize("shard", ["deps.rl", "skeleton.rl", "evolution.rl"])
def test_republished_checkpoint(shard):
    web = ROOT / "shards" / "web" / shard
    assert web.exists(), f"shards/web/{shard} missing — the republish has not run"
    manifest = json.loads(
        (ROOT / "shards" / "generations" / "gen-76dfda3dbbe3-0adb2ca5" / "manifest.json")
        .read_text())
    want = manifest["shards"][shard]
    sys.path.insert(0, str(ROOT / "src"))
    import relate
    db = relate.connect(str(web), read_only=True)
    nodes = next(iter(db.execute("MATCH (n) RETURN count(n) AS c")))["c"]
    edges = next(iter(db.execute("MATCH ()-[r]->() RETURN count(r) AS c")))["c"]
    db.close()
    assert nodes == want["nodes"], (nodes, want["nodes"])
    assert edges == want["edges"], (edges, want["edges"])


@pytest.mark.parametrize("shard", ["deps.rl", "skeleton.rl", "evolution.rl"])
def test_checkpoint_is_not_parquet(shard):
    """The Parquet checkpoint is refused by openBundle in the browser (the edge case);
    the republished checkpoint must be JSON or Markdown, not Parquet."""
    web = ROOT / "shards" / "web" / shard
    assert web.exists()
    data = web.read_bytes()
    assert data.find(b"PAR1") == -1, "Parquet checkpoint — refused by openBundle"
    # the bundle carries a JSON codec marker and a graph.json checkpoint member
    assert b'"codec": "json"' in data or b'"codec":"json"' in data, "no json codec marker"
    assert b"graph.json" in data, "no graph.json checkpoint member"


@pytest.mark.parametrize("shard", ["deps.rl", "skeleton.rl", "evolution.rl"])
def test_explorer_sample_copies_match(shard):
    """The Vercel deployment serves viewer/web as its root, so the one-click
    sample shards are copies inside viewer/web/shards/. They must match the
    canonical shards/web/ files byte for byte — a stale copy would show judges
    a different graph than the repository documents."""
    canonical = (ROOT / "shards" / "web" / shard).read_bytes()
    copy = (ROOT / "viewer" / "web" / "shards" / shard).read_bytes()
    assert copy == canonical, f"viewer/web/shards/{shard} differs from shards/web/{shard}"
