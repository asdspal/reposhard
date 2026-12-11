"""M3.1 acceptance: the CLI writes one complete generation directory."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import relate
from isolated_deps import build

ROOT = Path(__file__).resolve().parent.parent.parent


def _index(src, out):
    return subprocess.run(
        [sys.executable, "-m", "reposhard", "index", src, "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), check=False)


def test_cli_writes_generation_and_current():
    with tempfile.TemporaryDirectory() as tmp:
        src, commit = build(Path(tmp) / "src")
        out = Path(tmp) / "out"
        proc = _index(src, out)
        assert proc.returncode == 0, proc.stderr
        pointer = out / "current"
        assert pointer.exists(), "no current pointer"
        generation = pointer.read_text().strip()
        assert generation.startswith(f"gen-{commit[:12]}-")
        gen_dir = out / "generations" / generation
        assert gen_dir.is_dir()
        for name in ("skeleton.rl", "deps.rl", "evolution.rl", "manifest.json"):
            assert (gen_dir / name).exists(), f"missing {name} in the generation"
        manifest = json.loads((gen_dir / "manifest.json").read_text())
        assert manifest["generation"] == generation
        assert manifest["source_commit"] == commit
        assert manifest["schema_version"] == 1
        # every shard reopens through relate before M5.1 uses them
        for name in ("skeleton.rl", "deps.rl", "evolution.rl"):
            db = relate.connect(str(gen_dir / name))
            nodes = next(iter(db.execute("MATCH (n) RETURN count(n) AS c")))["c"]
            db.close()
            assert nodes == manifest["shards"][name]["nodes"]
        # the generation name and id8 are printed (blueprint 14.4 summary block)
        assert generation in proc.stdout


def test_identical_rebuild_reuses_generation():
    with tempfile.TemporaryDirectory() as tmp:
        src, _commit = build(Path(tmp) / "src")
        out = Path(tmp) / "out"
        assert _index(src, out).returncode == 0
        first = (out / "current").read_text().strip()
        assert _index(src, out).returncode == 0
        second = (out / "current").read_text().strip()
        assert first == second
        gens = list((out / "generations").iterdir())
        assert len([g for g in gens if g.is_dir()]) == 1
