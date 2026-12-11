"""Snapshot byte binding (OD-006 item 5; srd W7).

Every tool query runs against a private read-only snapshot materialized from
the exact bytes that were hashed: read each shard once, hash those bytes
against the manifest, copy those bytes into a private 0700 directory with
0400 files, open and query only the copy, rehash the original shard files
before returning (a change mid-call is shard_tampered), then delete the
snapshot. inject_hook(phase) is a test-only fault-injection hook with phases
after_hash, after_open, after_query.
"""

import hashlib
import os
import shutil
import tempfile
import time

import relate

from reposhard.generation import canonical_shard_bytes, shard_sha256
from reposhard.query_budget import (
    STATEMENT_BUDGET_S,
    QueryTimeout,
    current_budget_ms,
    is_timeout_error,
)
from reposhard.readpath import QUERY_COUNTER, ReadFailure

SNAPSHOT_ROOT = os.path.join(tempfile.gettempdir(), "reposhard-snapshots")


class SnapshotTampered(ReadFailure):
    def __init__(self, detail):
        super().__init__("shard_tampered", detail)


def _hash_bytes(data):
    return hashlib.sha256(canonical_shard_bytes(data)).hexdigest()


class Snapshot:
    """One materialized snapshot for a whole tool call: many statements, one
    hash verification pass, one recheck, one cleanup (OD-006 item 5)."""

    def __init__(self, handle):
        self.handle = handle
        self.dir = None
        self._dbs = {}

    def __enter__(self):
        self._deadline = time.monotonic() + current_budget_ms() / 1000.0
        handle = self.handle
        blobs = {}
        for name, entry in sorted(handle.manifest["shards"].items()):
            path = os.path.join(handle.gen_dir, name)
            if not os.path.exists(path):
                raise ReadFailure("shard_missing", name)
            with open(path, "rb") as fh:
                data = fh.read()
            if _hash_bytes(data) != entry["sha256"]:
                raise SnapshotTampered(f"{name} of {handle.generation}")
            blobs[name] = data
        os.makedirs(SNAPSHOT_ROOT, exist_ok=True)
        self.dir = tempfile.mkdtemp(prefix="snap-", dir=SNAPSHOT_ROOT)
        os.chmod(self.dir, 0o700)
        for name, data in blobs.items():
            target = os.path.join(self.dir, name)
            with open(target, "wb") as fh:
                fh.write(data)
            os.chmod(target, 0o400)
        return self

    def execute(self, shard, statement, params=None):
        if shard not in self._dbs:
            self._dbs[shard] = relate.connect(
                os.path.join(self.dir, shard), read_only=True)
        conn = self._dbs[shard]
        # the per-call budget (NFR-15): each statement gets at most the time
        # left in the call, never more than the 5.0 s statement timeout
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise QueryTimeout("per-call budget exhausted")
        conn.statement_timeout = min(STATEMENT_BUDGET_S, remaining)
        QUERY_COUNTER[0] += 1
        try:
            if params:
                return list(conn.execute(statement, params))
            return list(conn.execute(statement))
        except Exception as exc:
            if is_timeout_error(exc):
                raise QueryTimeout(str(exc)[:200])
            raise

    def recheck(self):
        handle = self.handle
        for name, entry in sorted(handle.manifest["shards"].items()):
            path = os.path.join(handle.gen_dir, name)
            if not os.path.exists(path) or shard_sha256(path) != entry["sha256"]:
                raise SnapshotTampered(f"{name} of {handle.generation}")

    def __exit__(self, *exc):
        for db in self._dbs.values():
            db.close()
        self._dbs = {}
        if self.dir:
            shutil.rmtree(self.dir, ignore_errors=True)
            self.dir = None
        try:
            if os.path.isdir(SNAPSHOT_ROOT) and not os.listdir(SNAPSHOT_ROOT):
                os.rmdir(SNAPSHOT_ROOT)
        except OSError:
            pass
        return False


def query(handle, shard, statement, inject_hook=None):
    hook = inject_hook or (lambda phase: None)
    manifest = handle.manifest
    blobs = {}
    for name, entry in sorted(manifest["shards"].items()):
        path = os.path.join(handle.gen_dir, name)
        if not os.path.exists(path):
            raise ReadFailure("shard_missing", name)
        with open(path, "rb") as fh:
            data = fh.read()
        if _hash_bytes(data) != entry["sha256"]:
            raise SnapshotTampered(f"{name} of {handle.generation}")
        blobs[name] = data
    hook("after_hash")

    os.makedirs(SNAPSHOT_ROOT, exist_ok=True)
    snap = tempfile.mkdtemp(prefix="snap-", dir=SNAPSHOT_ROOT)
    os.chmod(snap, 0o700)
    try:
        for name, data in blobs.items():
            target = os.path.join(snap, name)
            with open(target, "wb") as fh:
                fh.write(data)
            os.chmod(target, 0o400)
        db = relate.connect(os.path.join(snap, shard), read_only=True)
        db.statement_timeout = STATEMENT_BUDGET_S
        try:
            hook("after_open")
            QUERY_COUNTER[0] += 1
            try:
                rows = list(db.execute(statement))
            except Exception as exc:
                if is_timeout_error(exc):
                    raise QueryTimeout(str(exc)[:200])
                raise
            hook("after_query")
        finally:
            db.close()

        # recheck: the original bytes must still match the manifest before
        # any row is returned (OD-006 item 5)
        for name, entry in sorted(manifest["shards"].items()):
            path = os.path.join(handle.gen_dir, name)
            if not os.path.exists(path) or shard_sha256(path) != entry["sha256"]:
                raise SnapshotTampered(f"{name} of {handle.generation}")
        return rows
    finally:
        shutil.rmtree(snap, ignore_errors=True)
        try:
            if not os.listdir(SNAPSHOT_ROOT):
                os.rmdir(SNAPSHOT_ROOT)
        except OSError:
            pass
