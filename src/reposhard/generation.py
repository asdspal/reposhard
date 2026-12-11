"""Generation publication (blueprint 7.6 steps 1-4, OD-004 item 6, spike S-20).

id8 is the first 8 hex characters of the SHA-256 of the canonical object:
{"schema_version", "source_commit", "shards": [{"name", "sha256", "nodes",
"edges"} sorted by name]}, keys sorted, separators "," and ":", ensure_ascii,
UTF-8. The generation directory is gen-<commit12>-<id8>; byte-equal content
reuses it, anything else is generation_collision and current is unchanged.
"""

import hashlib
import json
import os
import re

COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
ID8_RE = re.compile(r"^[0-9a-f]{8}$")

# relate 1.6.0 embeds a random 16-byte generation segment in the parquet chunk
# names inside every shard file (ShardName::random in relate-storage), so the
# raw bytes of two identical rebuilds differ. NFR-01 requires identical shard
# hashes across runs, so the manifest sha256 is computed over the canonicalized
# bytes: the random segment is zeroed, everything else is hashed as stored.
# Readers use the same canonicalization, so any content tampering still flips
# the hash (spec-gap deviation recorded in the M3.1 evidence).
CHUNK_NAME_RE = re.compile(
    rb"((?:nodes|relationships)/-?[0-9]+-[0-9]+-)[0-9a-f]{32}(\.parquet)")


def canonical_shard_bytes(data):
    return CHUNK_NAME_RE.sub(lambda m: m.group(1) + b"0" * 32 + m.group(2), data)


def shard_sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(canonical_shard_bytes(fh.read())).hexdigest()


class InjectedCrash(RuntimeError):
    """Test-only crash injection (M3.2): bypasses cleanup like a real crash."""


class GenerationCollision(Exception):
    """The target name exists with different canonical bytes (7.6 step 3)."""


def canonical_bytes(schema_version, source_commit, shards):
    ordered = sorted(
        ({"name": s["name"], "sha256": s["sha256"], "nodes": s["nodes"], "edges": s["edges"]}
         for s in shards),
        key=lambda s: s["name"])
    obj = {"schema_version": schema_version, "source_commit": source_commit, "shards": ordered}
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def id8(data):
    return hashlib.sha256(data).hexdigest()[:8]


def generation_name(commit, id8hex):
    if not COMMIT_RE.match(commit):
        raise ValueError(f"malformed source commit: {commit!r}")
    if not ID8_RE.match(id8hex):
        raise ValueError(f"malformed id8: {id8hex!r}")
    return f"gen-{commit[:12]}-{id8hex}"


def publish_decision(existing_bytes, new_bytes):
    if existing_bytes is None:
        return "create"
    if existing_bytes == new_bytes:
        return "reuse"
    return "generation_collision"


def canonical_from_manifest(manifest):
    """The canonical object recomputed from a published manifest.json."""
    named = [dict(entry, name=shard_name) for shard_name, entry in manifest["shards"].items()]
    return canonical_bytes(manifest["schema_version"], manifest["source_commit"], named)


def fsync_tree(path):
    for base, _dirs, files in os.walk(path):
        for name in files:
            fd = os.open(os.path.join(base, name), os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)


def publish(out_dir, stage_dir, commit, schema_version, shards, fault=None):
    """Publish the staged generation under out_dir (7.6 steps 3-4).

    stage_dir holds the shard files; the manifest is written here because the
    generation field depends on id8. fault is a test-only hook naming a crash
    point (M3.2). Returns {"status", "generation", "id8"}.
    """
    named = [dict(entry, name=shard_name) for shard_name, entry in shards.items()]
    canon = canonical_bytes(schema_version, commit, named)
    gid = id8(canon)
    name = generation_name(commit, gid)
    manifest = {
        "generation": name,
        "source_commit": commit,
        "schema_version": schema_version,
        "shards": shards,
    }
    with open(os.path.join(stage_dir, "manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    fsync_tree(stage_dir)
    if fault == "mid_build":
        raise InjectedCrash("injected crash: mid_build")

    generations = os.path.join(out_dir, "generations")
    os.makedirs(generations, exist_ok=True)
    target = os.path.join(generations, name)
    status = "created"
    if os.path.isdir(target):
        with open(os.path.join(target, "manifest.json")) as fh:
            existing = canonical_from_manifest(json.load(fh))
        decision = publish_decision(existing, canon)
        if decision == "generation_collision":
            raise GenerationCollision(name)
        import shutil
        shutil.rmtree(stage_dir)
        status = "reused"
    else:
        os.rename(stage_dir, target)
    os.makedirs(os.path.join(target, "readers"), exist_ok=True)
    if fault == "after_rename":
        raise InjectedCrash("injected crash: after_rename")

    pointer_tmp = os.path.join(out_dir, "current.tmp")
    with open(pointer_tmp, "w") as fh:
        fh.write(name + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    if fault == "pointer_tmp":
        raise InjectedCrash("injected crash: pointer_tmp")
    os.replace(pointer_tmp, os.path.join(out_dir, "current"))
    return {"status": status, "generation": name, "id8": gid}
