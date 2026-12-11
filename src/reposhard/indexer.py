"""The full indexer (M2.6): one command writes the three shards and the manifest.

Runs the M2.1 to M2.5 writers and the M1.8 history stage into a temporary
directory, then publishes skeleton.rl, deps.rl, evolution.rl and manifest.json
into the output directory with node/edge counts, byte sizes and sha256 hashes.
"""

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile

import relate

from reposhard.calls import resolve_repo_calls
from reposhard.deps import (
    extract_imports,
    extract_symbols,
    extract_tests,
    is_test_file,
    write_call_rows,
    write_deps_rows,
    write_import_rows,
    write_tested_by_rows,
)
from reposhard.errors import ResourceLimit
from reposhard.evolution import write_evolution_shard
from reposhard.git_history import head_files, read_history
from reposhard.limits import ast_depth, classify_path, extension_of
from reposhard.names import repo_module_files
from reposhard.skeleton import (
    discover_modules,
    write_module_rows,
    write_public_api_rows,
)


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


def is_public_row(row):
    return all(not part.startswith("_") for part in row["qualname"].split("."))


def all_files(repo):
    out = []
    for base, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "__pycache__"))
        for name in sorted(files):
            out.append(os.path.relpath(os.path.join(base, name), repo).replace(os.sep, "/"))
    return sorted(out)


def collect(repo):
    """Parse the repository and collect every row set (no database writes).

    Every file is classified with limits.py before it is parsed; each skip
    gives one reason and the records feed the index summary (14.2).
    """
    index = repo_module_files(repo)
    files = []
    symbols = []
    tests = []
    symbols_by_file = {}
    import_rows = []
    unresolved = []
    skipped = []
    for rel in all_files(repo):
        full = os.path.join(repo, rel)
        size = os.path.getsize(full)
        if not rel.endswith(".py"):
            reason = classify_path(rel, size, None)
            skipped.append({"path": rel, "reason": reason, "extension": extension_of(rel)})
            continue
        if size > 2 * 1024 * 1024:
            skipped.append({"path": rel, "reason": "file_too_large", "extension": ".py"})
            continue
        with open(full, "rb") as fh:
            raw = fh.read()
        try:
            source = raw.decode("utf-8")
            encoding_failed = False
        except UnicodeDecodeError:
            source = raw.decode("utf-8", errors="replace")
            encoding_failed = True
        if encoding_failed:
            skipped.append({"path": rel, "reason": "parse_error", "extension": ".py"})
            continue
        try:
            tree = ast.parse(source)
        except (SyntaxError, ValueError):
            skipped.append({"path": rel, "reason": "parse_error", "extension": ".py"})
            continue
        depth = ast_depth(tree)
        if depth > 100:
            skipped.append({"path": rel, "reason": "too_deep", "extension": ".py"})
            continue
        files.append(rel)
        if is_test_file(rel):
            tests.extend(extract_tests(rel, tree))
        else:
            rows = extract_symbols(rel, tree)
            symbols_by_file[rel] = rows
            symbols.extend(rows)
        irows, iunres = extract_imports(rel, tree, index, full)
        import_rows.extend(irows)
        unresolved.extend(iunres)
    result = resolve_repo_calls(repo, files, index, symbols_by_file)
    unresolved.extend(result["unresolved"])
    # batch units (OD-003 item 4): the RSS and elapsed budget is checked before
    # each unit is added; a breach raises ResourceLimit before anything is written
    from reposhard.batch import units_for

    work_items = []
    for rel in files:
        full = os.path.join(repo, rel)
        with open(full, errors="replace") as fh:
            try:
                nodes = sum(1 for _ in ast.walk(ast.parse(fh.read())))
            except (SyntaxError, ValueError):
                nodes = 0
        work_items.append((1, nodes, rel))
    units = units_for(work_items)
    # modules only for files that entered the graph: a skipped file contributes
    # no node of any kind (blueprint 14.2, OD-004 item 1)
    indexed = set(files)
    modules = [m for m in discover_modules(repo) if m["path"] in indexed]
    public_by_file = {
        rel: [r for r in rows if is_public_row(r)]
        for rel, rows in symbols_by_file.items()
    }
    return {
        "files": files,
        "symbols": symbols,
        "tests": tests,
        "import_rows": import_rows,
        "calls": result["calls"],
        "tested_by": result["tested_by"],
        "unresolved": unresolved,
        "skipped": skipped,
        "modules": modules,
        "public_by_file": public_by_file,
        "class_counts": result["class_counts"],
        "batch_units": len(units),
    }


def _counts(db):
    nodes = next(iter(db.execute("MATCH (n) RETURN count(n) AS c")))["c"]
    edges = next(iter(db.execute("MATCH ()-[r]->() RETURN count(r) AS c")))["c"]
    return nodes, edges


def write_shards(rows, included, head, stage_dir, vector=False):
    counts = {}
    skeleton_path = os.path.join(stage_dir, "skeleton.rl")
    db = relate.connect(skeleton_path)
    write_module_rows(db, rows["modules"])
    if vector:
        from reposhard.vector import write_embeddings
        write_embeddings(db, rows["modules"])
    module_paths = {m["path"] for m in rows["modules"]}
    for rel, public in sorted(rows["public_by_file"].items()):
        if rel in module_paths:
            write_public_api_rows(db, rel, public)
    counts["skeleton.rl"] = _counts(db)
    db.close()

    deps_path = os.path.join(stage_dir, "deps.rl")
    db = relate.connect(deps_path)
    write_deps_rows(db, rows["files"], rows["symbols"], rows["tests"])
    write_import_rows(db, rows["import_rows"])
    write_call_rows(db, rows["calls"])
    write_tested_by_rows(db, rows["tested_by"])
    counts["deps.rl"] = _counts(db)
    db.close()

    counts["evolution.rl"] = write_evolution_shard(
        os.path.join(stage_dir, "evolution.rl"), included, head)
    return counts


def parse_in_worker(repo, memory_limit=2 * 1024**3, timeout=300):
    """Run the extraction in one supervised worker subprocess (blueprint 7.4)."""
    from reposhard.worker import run_supervised

    fd, payload = tempfile.mkstemp(suffix="-rows.json")
    os.close(fd)
    os.unlink(payload)
    try:
        status, _proc = run_supervised(
            [sys.executable, "-m", "reposhard.worker_child", os.path.abspath(repo), payload],
            timeout=timeout, memory_limit=memory_limit)
        if status != "ok":
            raise ResourceLimit(f"parse worker over limit ({status})")
        with open(payload) as fh:
            return json.load(fh)
    finally:
        if os.path.exists(payload):
            os.unlink(payload)


def index(repo, out_dir, memory_limit=2 * 1024**3, timeout=300, fault=None, vector=False):
    """Index the repository at repo into shard files under out_dir.

    The parse runs in the supervised worker; an over-limit batch raises
    ResourceLimit before any shard is written to the output directory
    (OD-010 item 3).
    """
    os.makedirs(out_dir, exist_ok=True)
    for entry in os.listdir(out_dir):
        if entry.startswith("tmp-"):
            shutil.rmtree(os.path.join(out_dir, entry), ignore_errors=True)
    commit = source_commit(repo)
    rows = parse_in_worker(repo, memory_limit=memory_limit, timeout=timeout)
    _, included, _ = read_history(repo)
    head = head_files(repo)

    # 7.6 step 1: the build happens in a temp directory under the output
    # directory, so the rename in step 3 is atomic on one file system
    stage = tempfile.mkdtemp(prefix="tmp-", dir=out_dir)
    try:
        counts = write_shards(rows, included, head, stage, vector=vector)
        shards = {}
        from reposhard.generation import publish, shard_sha256

        for name in ("skeleton.rl", "deps.rl", "evolution.rl"):
            path = os.path.join(stage, name)
            nodes, edges = counts[name]
            shards[name] = {
                "nodes": nodes,
                "edges": edges,
                "bytes": os.path.getsize(path),
                "sha256": shard_sha256(path),
            }

        result = publish(out_dir, stage, commit, 1, shards, fault=fault)
    except Exception:
        from reposhard.generation import InjectedCrash

        # an injected crash simulates a hard kill: the temp directory is left
        # behind exactly where the crash happened (7.6 crash table)
        if not isinstance(sys.exc_info()[1], InjectedCrash) and os.path.isdir(stage):
            shutil.rmtree(stage, ignore_errors=True)
        raise
    manifest = {
        "generation": result["generation"],
        "source_commit": commit,
        "schema_version": 1,
        "shards": shards,
        "skipped": rows["skipped"],
        "publish_status": result["status"],
        "id8": result["id8"],
    }
    return manifest
