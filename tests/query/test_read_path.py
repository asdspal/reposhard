"""M3.3 acceptance: one fixture per blueprint 7.6 error code, marker discipline,
shard hash verification before any query."""
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

import pytest
from isolated_deps import build

from reposhard.indexer import index
from reposhard import readpath


def make_out(tmp, tamper=None):
    src, _c = build(Path(tmp) / "src")
    out = Path(tmp) / "out"
    index(str(src), str(out))
    generation = (out / "current").read_text().strip()
    if tamper:
        tamper(out, generation)
    return out, generation


def test_success_path_marker_lifecycle():
    with tempfile.TemporaryDirectory() as tmp:
        out, generation = make_out(tmp)
        handle = readpath.open_current(str(out))
        assert handle.generation == generation
        marker = Path(handle.marker_path)
        assert marker.exists(), "reader marker must exist while open"
        assert marker.parent.name == "readers"
        rows = handle.execute("skeleton.rl", "MATCH (n) RETURN count(n) AS c")
        assert next(iter(rows))["c"] == 15
        handle.close()
        assert not marker.exists(), "marker must be removed on close"


def test_no_current_generation():
    with tempfile.TemporaryDirectory() as tmp:
        with pytest.raises(readpath.ReadFailure) as exc:
            readpath.open_current(tmp)
        assert exc.value.code == "no_current_generation"


def test_generation_missing():
    with tempfile.TemporaryDirectory() as tmp:
        out, _g = make_out(tmp)
        (out / "current").write_text("gen-000000000000-00000000\n")
        with pytest.raises(readpath.ReadFailure) as exc:
            readpath.open_current(str(out))
        assert exc.value.code == "generation_missing"


def test_manifest_missing():
    with tempfile.TemporaryDirectory() as tmp:
        out, generation = make_out(tmp)
        os.remove(out / "generations" / generation / "manifest.json")
        with pytest.raises(readpath.ReadFailure) as exc:
            readpath.open_current(str(out))
        assert exc.value.code == "manifest_missing"
    with tempfile.TemporaryDirectory() as tmp:
        out, generation = make_out(tmp)
        (out / "generations" / generation / "manifest.json").write_text("{not json")
        with pytest.raises(readpath.ReadFailure) as exc:
            readpath.open_current(str(out))
        assert exc.value.code == "manifest_missing"


def test_generation_mismatch():
    with tempfile.TemporaryDirectory() as tmp:
        out, generation = make_out(tmp)
        mpath = out / "generations" / generation / "manifest.json"
        manifest = json.loads(mpath.read_text())
        manifest["generation"] = "gen-000000000000-00000000"
        mpath.write_text(json.dumps(manifest))
        with pytest.raises(readpath.ReadFailure) as exc:
            readpath.open_current(str(out))
        assert exc.value.code == "generation_mismatch"


def test_shard_missing():
    with tempfile.TemporaryDirectory() as tmp:
        out, generation = make_out(tmp)
        os.remove(out / "generations" / generation / "deps.rl")
        with pytest.raises(readpath.ReadFailure) as exc:
            readpath.open_current(str(out))
        assert exc.value.code == "shard_missing"


def test_shard_tampered_before_any_query():
    with tempfile.TemporaryDirectory() as tmp:
        out, generation = make_out(tmp)
        readpath.QUERY_COUNTER[0] = 0
        shard = out / "generations" / generation / "evolution.rl"
        with open(shard, "ab") as fh:
            fh.write(b"x")
        with pytest.raises(readpath.ReadFailure) as exc:
            readpath.open_current(str(out))
        assert exc.value.code == "shard_tampered"
        assert readpath.QUERY_COUNTER[0] == 0, "no query may run after shard_tampered"


def test_generation_changed_when_pointer_moves():
    with tempfile.TemporaryDirectory() as tmp:
        out, generation = make_out(tmp)
        gen_dir = out / "generations" / generation
        # make the pointed generation unreadable, and flip the pointer on every retry
        shutil.rmtree(gen_dir)
        flips = []

        def flip(_attempt):
            name = "gen-%012x-%08x" % (len(flips), len(flips))
            flips.append(name)
            (out / "current").write_text(name + "\n")

        with pytest.raises(readpath.ReadFailure) as exc:
            readpath.open_current(str(out), on_retry=flip, retry_wait=0.001)
        assert exc.value.code == "generation_changed"
        assert len(flips) == 3, "three retries after the first attempt"


def test_stable_failure_returns_last_code_not_changed():
    with tempfile.TemporaryDirectory() as tmp:
        out, generation = make_out(tmp)
        shutil.rmtree(out / "generations" / generation)
        with pytest.raises(readpath.ReadFailure) as exc:
            readpath.open_current(str(out), retry_wait=0.001)
        assert exc.value.code == "generation_missing"


def test_stale_marker_removed():
    with tempfile.TemporaryDirectory() as tmp:
        out, generation = make_out(tmp)
        readers = out / "generations" / generation / "readers"
        stale = readers / "99999999-deadbeef"
        stale.write_text("")
        handle = readpath.open_current(str(out))
        assert not stale.exists(), "stale marker (dead pid) must be removed"
        handle.close()
