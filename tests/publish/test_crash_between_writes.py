"""M3.2 acceptance: after each injected crash the previous generation stays readable.

Crash table (blueprint 7.6, MEASURED in the S-7 publish tests):
  baseline      no crash                  -> gen-B published
  mid_build     crash during shard build  -> reader sees gen-A; one temp dir left
  after_rename  crash after the rename    -> reader sees gen-A
  pointer_tmp   crash after current.tmp   -> reader sees gen-A
"""
import json
import subprocess
import tempfile
from pathlib import Path

import pytest
from isolated_deps import build

from reposhard.generation import InjectedCrash
from reposhard.indexer import index

ROOT = Path(__file__).resolve().parent.parent.parent


def _gen_a(out):
    return (Path(out) / "current").read_text().strip()


def _readable(out, generation):
    gen = Path(out) / "generations" / generation
    manifest = json.loads((gen / "manifest.json").read_text())
    return generation.startswith("gen-") and manifest["generation"] == generation


def _add_commit(src):
    subprocess.run(["git", "-C", str(src), "commit", "--allow-empty", "-q", "-m", "second"],
                   check=True, env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                                    "PATH": "/usr/bin:/bin"})


def test_baseline_publishes_new_generation():
    with tempfile.TemporaryDirectory() as tmp:
        src, _c = build(Path(tmp) / "src")
        out = Path(tmp) / "out"
        index(str(src), str(out))
        gen_a = _gen_a(out)
        _add_commit(src)
        index(str(src), str(out))
        assert _gen_a(out) != gen_a
        assert _readable(out, _gen_a(out))


@pytest.mark.parametrize("fault", ["mid_build", "after_rename", "pointer_tmp"])
def test_crash_keeps_previous_generation(fault):
    with tempfile.TemporaryDirectory() as tmp:
        src, _c = build(Path(tmp) / "src")
        out = Path(tmp) / "out"
        index(str(src), str(out))
        gen_a = _gen_a(out)
        _add_commit(src)
        with pytest.raises(InjectedCrash):
            index(str(src), str(out), fault=fault)
        assert _gen_a(out) == gen_a, f"{fault}: current moved away from gen-A"
        assert _readable(out, gen_a)
        if fault == "mid_build":
            left = [e for e in out.iterdir() if e.name.startswith("tmp-")]
            assert len(left) == 1, "mid_build must leave exactly one temp directory"
        if fault == "after_rename":
            # the renamed generation may exist, but current still names gen-A
            assert _readable(out, gen_a)
        if fault == "pointer_tmp":
            assert (out / "current.tmp").exists(), "current.tmp should be left behind"
