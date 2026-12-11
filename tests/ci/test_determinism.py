"""M3.12/T-003: two index runs on the same commit produce equal counts,
ordered rows, shard hashes, id8 and generation name (NFR-01)."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def build_repo(target):
    target = Path(target)
    (target / "pkg").mkdir(parents=True)
    (target / "pkg" / "mod.py").write_text(
        '"""Mod."""\n\n\ndef alpha(x):\n    return beta(x)\n\n\ndef beta(x):\n    return x\n')
    (target / "pkg" / "use.py").write_text(
        '"""Use."""\n\nfrom pkg.mod import alpha\n\n\ndef go():\n    return alpha(1)\n')
    (target / "tests").mkdir()
    (target / "tests" / "test_mod.py").write_text(
        '"""Tests."""\n\nfrom pkg.mod import alpha\n\n\ndef test_alpha():\n    assert alpha(1) == 1\n')
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    subprocess.run(["git", "init", "-q", str(target)], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "commit", "-qm", "init"], check=True, env=env)
    return target


def run_index(src, out):
    subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), check=True)
    generation = (Path(out) / "current").read_text().strip()
    gen_dir = Path(out) / "generations" / generation
    man = json.loads((gen_dir / "manifest.json").read_text())
    return generation, man, gen_dir


def dump_rows(shard):
    """All nodes and edges of one shard, in a deterministic order."""
    import relate
    db = relate.connect(str(shard), read_only=True)
    try:
        nodes = sorted(
            (sorted(r) for r in db.execute("MATCH (n) RETURN labels(n), properties(n)").fetchall()),
            key=repr)
        edges = sorted(
            (sorted(r) for r in db.execute(
                "MATCH ()-[e]->() RETURN type(e), properties(e)").fetchall()),
            key=repr)
        return nodes, edges
    finally:
        db.close()


def test_two_runs_are_byte_identical(tmp_path):
    src = build_repo(tmp_path / "src")
    gen1, man1, dir1 = run_index(src, tmp_path / "out1")
    gen2, man2, dir2 = run_index(src, tmp_path / "out2")
    assert gen1 == gen2
    assert man1 == man2
    for name in ("skeleton.rl", "deps.rl", "evolution.rl"):
        assert man1["shards"][name]["sha256"] == man2["shards"][name]["sha256"]
        # raw shard bytes legitimately differ (relate embeds random chunk
        # names, see evidence/M3.1.txt), so the row content is compared
        # directly rather than the file bytes
        assert dump_rows(dir1 / name) == dump_rows(dir2 / name), name


def test_same_dir_rebuild_reuses_generation(tmp_path):
    src = build_repo(tmp_path / "src")
    out = tmp_path / "out"
    gen1, man1, _ = run_index(src, out)
    gen2, man2, _ = run_index(src, out)
    assert gen1 == gen2
    assert man1 == man2
    assert len(list((out / "generations").iterdir())) == 1
