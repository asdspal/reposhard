"""Walking-skeleton indexer (M0.9).

Writes skeleton.rl, deps.rl, evolution.rl and manifest.json into the output
directory. The skeleton shard holds one Module node per .py file.
"""

import json
import os
import subprocess

import relate


def source_commit(repo):
    proc = subprocess.run(
        ["git", "-C", repo, "rev-parse", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"not a git repository: {repo}")
    return proc.stdout.strip()


def python_files(repo):
    out = []
    for base, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in sorted(files):
            if name.endswith(".py"):
                full = os.path.join(base, name)
                rel = os.path.relpath(full, repo)
                out.append(rel)
    return sorted(out)


def index(repo, out_dir):
    """Index the repository at repo into shard files under out_dir."""
    os.makedirs(out_dir, exist_ok=True)
    commit = source_commit(repo)
    files = python_files(repo)

    counts = {}
    skeleton_path = os.path.join(out_dir, "skeleton.rl")
    if os.path.exists(skeleton_path):
        os.remove(skeleton_path)
    db = relate.connect(skeleton_path)
    rows = []
    for rel in files:
        full = os.path.join(repo, rel)
        with open(full, errors="replace") as fh:
            loc = sum(1 for line in fh if line.strip())
        rows.append({"path": rel, "summary": "", "loc": loc})
    if rows:
        db.execute(
            "UNWIND $rows AS r CREATE (:Module {path: r.path, summary: r.summary, loc: r.loc})",
            {"rows": rows},
        )
    counts["skeleton.rl"] = _counts(db)
    db.close()

    deps_path = os.path.join(out_dir, "deps.rl")
    if os.path.exists(deps_path):
        os.remove(deps_path)
    db = relate.connect(deps_path)
    counts["deps.rl"] = _counts(db)
    db.close()

    from reposhard.evolution import write_evolution_shard
    from reposhard.git_history import head_files, read_history

    _, included, _ = read_history(repo)
    counts["evolution.rl"] = write_evolution_shard(
        os.path.join(out_dir, "evolution.rl"), included, head_files(repo))

    manifest = {
        "source_commit": commit,
        "schema_version": 1,
        "shards": {
            name: {"nodes": counts[name][0], "edges": counts[name][1]}
            for name in ("skeleton.rl", "deps.rl", "evolution.rl")
        },
    }
    with open(os.path.join(out_dir, "manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
    return manifest


def _counts(db):
    nodes = next(iter(db.execute("MATCH (n) RETURN count(n) AS c")))["c"]
    edges = next(iter(db.execute("MATCH ()-[r]->() RETURN count(r) AS c")))["c"]
    return nodes, edges
