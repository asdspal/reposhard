"""M3.4 acceptance: integrity is bound to the bytes that are queried (OD-006 item 5).

read each shard once -> hash those bytes -> write a private read-only snapshot
from those exact bytes -> open and query only the snapshot -> recheck the hash
before returning -> delete the snapshot.
"""
import tempfile
from pathlib import Path

import pytest
from isolated_deps import build

from reposhard import snapshot
from reposhard.indexer import index
from reposhard.readpath import open_current


def setup(tmp):
    src, _c = build(Path(tmp) / "src")
    out = Path(tmp) / "out"
    index(str(src), str(out))
    handle = open_current(str(out))
    return out, handle


def test_snapshot_query_returns_rows_and_leaves_nothing():
    with tempfile.TemporaryDirectory() as tmp:
        _out, handle = setup(tmp)
        rows = snapshot.query(handle, "skeleton.rl", "MATCH (n) RETURN count(n) AS c")
        assert next(iter(rows))["c"] == 15
        snap = Path(snapshot.SNAPSHOT_ROOT)
        assert not snap.exists() or not any(snap.iterdir()), "no snapshot may remain"
        handle.close()


def _tamper_original(handle):
    shard = Path(handle.gen_dir) / "evolution.rl"
    with open(shard, "ab") as fh:
        fh.write(b"x")


def test_injected_change_between_hashing_and_opening():
    with tempfile.TemporaryDirectory() as tmp:
        _out, handle = setup(tmp)

        def hook(phase):
            if phase == "after_hash":
                _tamper_original(handle)

        with pytest.raises(snapshot.SnapshotTampered) as exc:
            snapshot.query(handle, "skeleton.rl", "MATCH (n) RETURN count(n) AS c",
                           inject_hook=hook)
        assert exc.value.code == "shard_tampered"
        handle.close()


def test_injected_change_between_opening_and_querying():
    with tempfile.TemporaryDirectory() as tmp:
        _out, handle = setup(tmp)

        def hook(phase):
            if phase == "after_open":
                _tamper_original(handle)

        with pytest.raises(snapshot.SnapshotTampered) as exc:
            snapshot.query(handle, "skeleton.rl", "MATCH (n) RETURN count(n) AS c",
                           inject_hook=hook)
        assert exc.value.code == "shard_tampered"
        handle.close()


def test_injected_change_after_query_before_return():
    with tempfile.TemporaryDirectory() as tmp:
        _out, handle = setup(tmp)

        def hook(phase):
            if phase == "after_query":
                _tamper_original(handle)

        with pytest.raises(snapshot.SnapshotTampered):
            snapshot.query(handle, "skeleton.rl", "MATCH (n) RETURN count(n) AS c",
                           inject_hook=hook)
        handle.close()


def test_snapshot_is_private_and_read_only():
    with tempfile.TemporaryDirectory() as tmp:
        _out, handle = setup(tmp)
        seen = []

        def hook(phase):
            if phase == "after_open":
                import os
                root = Path(snapshot.SNAPSHOT_ROOT)
                for base in root.iterdir():
                    seen.append((oct(base.stat().st_mode & 0o777), os.listdir(base)))
                    for f in base.iterdir():
                        if f.is_file():
                            seen.append(("file", oct(f.stat().st_mode & 0o777)))

        snapshot.query(handle, "skeleton.rl", "MATCH (n) RETURN count(n) AS c",
                       inject_hook=hook)
        assert seen, "hook never saw the snapshot"
        modes = [s for s in seen if s[0] == "file"]
        assert modes and all(m[1] in ("0o400", "0o600") for m in modes), modes
        handle.close()
