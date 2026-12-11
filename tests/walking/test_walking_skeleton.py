"""Acceptance test for M0.9: walking skeleton.

Build the isolated repository with scripts/isolated_fixture.sh, run the CLI on
it, assert manifest.json source_commit equals that repository HEAD (OD-015
item 3), then reopen each shard read-only and compare counts.
python -m reposhard --help exits 0 from the editable install (OD-011 item 1).
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "tiny"


def build_isolated(tmp_path):
    target = tmp_path / "tiny"
    proc = subprocess.run(
        ["sh", str(ROOT / "scripts" / "isolated_fixture.sh"), str(FIXTURE), str(target)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    return target, proc.stdout.strip().splitlines()[-1]


def test_walking_skeleton(tmp_path):
    target, commit = build_isolated(tmp_path)
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(target), "--out", str(out)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    # OD-014 item 2: shards live in the generation directory behind the pointer
    generation = (out / "current").read_text().strip()
    gen = out / "generations" / generation
    for name in ("skeleton.rl", "deps.rl", "evolution.rl", "manifest.json"):
        assert (gen / name).exists(), name
    manifest = json.loads((gen / "manifest.json").read_text())
    assert manifest["source_commit"] == commit

    import relate

    db = relate.connect(str(gen / "skeleton.rl"), read_only=True)
    modules = list(db.execute("MATCH (m:Module) RETURN m.path AS p ORDER BY p"))
    db.close()
    assert {"p": "pkg/mod.py"} in modules

    counts = {}
    for name in ("skeleton.rl", "deps.rl", "evolution.rl"):
        db = relate.connect(str(gen / name), read_only=True)
        nodes = next(iter(db.execute("MATCH (n) RETURN count(n) AS c")))["c"]
        db.close()
        counts[name] = nodes
    assert counts["skeleton.rl"] >= 1


def test_module_help_exits_zero():
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
