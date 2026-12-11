"""M3.2 acceptance: a temp directory left by a crash is removed by the next index run."""
import tempfile
from pathlib import Path

import pytest
from isolated_deps import build

from reposhard.generation import InjectedCrash
from reposhard.indexer import index


def test_next_index_removes_crash_temp_dir():
    with tempfile.TemporaryDirectory() as tmp:
        src, _c = build(Path(tmp) / "src")
        out = Path(tmp) / "out"
        index(str(src), str(out))
        with pytest.raises(InjectedCrash):
            index(str(src), str(out), fault="mid_build")
        assert any(e.name.startswith("tmp-") for e in out.iterdir())
        index(str(src), str(out))
        assert not any(e.name.startswith("tmp-") for e in out.iterdir())
        # stale current.tmp from a pointer_tmp crash is overwritten harmlessly
        with pytest.raises(InjectedCrash):
            index(str(src), str(out), fault="pointer_tmp")
        assert (out / "current.tmp").exists()
        index(str(src), str(out))
        assert not (out / "current.tmp").exists()
