"""M2.6 acceptance: python -m reposhard index writes the three shards + manifest."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import relate
from isolated_deps import build

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "deps_fixture"


def _counts(path):
    db = relate.connect(str(path))
    nodes = next(iter(db.execute("MATCH (n) RETURN count(n) AS c")))["c"]
    edges = next(iter(db.execute("MATCH ()-[r]->() RETURN count(r) AS c")))["c"]
    db.close()
    return nodes, edges


def test_cli_index_writes_three_shards_and_manifest():
    with tempfile.TemporaryDirectory() as tmp:
        src, commit = build(Path(tmp) / "src")
        out = Path(tmp) / "out"
        proc = subprocess.run(
            [sys.executable, "-m", "reposhard", "index", src, "--out", str(out)],
            capture_output=True, text=True, cwd=str(ROOT), check=False)
        assert proc.returncode == 0, proc.stderr
        generation = (out / "current").read_text().strip()
        gen = out / "generations" / generation
        for name in ("skeleton.rl", "deps.rl", "evolution.rl", "manifest.json"):
            assert (gen / name).exists(), f"missing {name}"
        manifest = json.loads((gen / "manifest.json").read_text())
        assert manifest["source_commit"] == commit

        sn, se = _counts(gen / "skeleton.rl")
        # 6 modules + 9 public API rows, 9 EXPOSES edges
        assert (sn, se) == (15, 9), f"skeleton counts {(sn, se)}"

        dn, de = _counts(gen / "deps.rl")
        # 7 files + 9 symbols + 3 tests; 9 DEFINED_IN + 8 IMPORTS + 4 CALLS + 4 TESTED_BY
        assert (dn, de) == (19, 25), f"deps counts {(dn, de)}"

        evo_want = json.loads((FIXTURE / "evolution_expected.json").read_text())
        en, ee = _counts(gen / "evolution.rl")
        assert (en, ee) == (evo_want["file_nodes"], evo_want["co_changed_with_edges"])


def test_manifest_shard_hashes_and_counts():
    import hashlib

    from reposhard.generation import canonical_shard_bytes
    with tempfile.TemporaryDirectory() as tmp:
        src, _commit = build(Path(tmp) / "src")
        out = Path(tmp) / "out"
        proc = subprocess.run(
            [sys.executable, "-m", "reposhard", "index", src, "--out", str(out)],
            capture_output=True, text=True, cwd=str(ROOT), check=False)
        assert proc.returncode == 0, proc.stderr
        generation = (out / "current").read_text().strip()
        gen = out / "generations" / generation
        manifest = json.loads((gen / "manifest.json").read_text())
        for name in ("skeleton.rl", "deps.rl", "evolution.rl"):
            blob = (gen / name).read_bytes()
            entry = manifest["shards"][name]
            assert entry["sha256"] == hashlib.sha256(canonical_shard_bytes(blob)).hexdigest()
            assert entry["bytes"] == len(blob)
            nodes, edges = _counts(gen / name)
            assert (entry["nodes"], entry["edges"]) == (nodes, edges)
