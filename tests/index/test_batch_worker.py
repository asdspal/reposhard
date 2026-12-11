"""M2.8 acceptance: batch units and the supervised parse worker."""
import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

from reposhard.batch import BatchUnit, check_budget
from reposhard.errors import ResourceLimit
from reposhard.worker import run_supervised

pytestmark = pytest.mark.skipif(not hasattr(os, "fork"), reason="POSIX-only supervision")


def test_unit_closes_at_64_commits():
    unit = BatchUnit()
    for i in range(63):
        assert unit.add(commits=1, ast_nodes=0, item=i) is True
        assert not unit.closed
    assert unit.add(commits=1, ast_nodes=0, item=63) is True
    assert unit.closed
    assert not unit.can_accept(commits=1, ast_nodes=0)


def test_unit_closes_at_10000_ast_nodes():
    unit = BatchUnit()
    assert unit.add(commits=1, ast_nodes=9999, item="a")
    assert not unit.closed
    assert unit.add(commits=1, ast_nodes=1, item="b")
    assert unit.closed
    # an item that would cross the budget is not added to a closing unit
    unit2 = BatchUnit()
    unit2.add(commits=1, ast_nodes=9000, item="a")
    assert not unit2.can_accept(commits=1, ast_nodes=1001)
    assert unit2.can_accept(commits=1, ast_nodes=1000)


def test_budget_check_raises_over_limit():
    check_budget(rss_limit=10**12, elapsed_limit=10**6, start=0.0)
    with pytest.raises(ResourceLimit):
        check_budget(rss_limit=1, elapsed_limit=10**6, start=0.0)
    with pytest.raises(ResourceLimit):
        check_budget(rss_limit=10**12, elapsed_limit=-1, start=0.0)


def test_over_limit_worker_killed_output_unchanged():
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        out.mkdir()
        sentinel = out / "existing.txt"
        sentinel.write_text("untouched")
        before = sorted(os.listdir(str(out)))
        # tiny address-space limit: the child python cannot even start (POSIX RLIMIT_AS)
        payload = Path(tmp) / "rows.json"
        status, _proc = run_supervised(
            [sys.executable, "-m", "reposhard.worker_child", "/nonexistent", str(payload)],
            timeout=30, memory_limit=16 * 1024 * 1024)
        assert status == "resource_limit"
        assert sorted(os.listdir(str(out))) == before
        assert sentinel.read_text() == "untouched"
        assert not payload.exists() or json.loads(payload.read_text() or "null") is None


def test_worker_completes_under_limit():
    with tempfile.TemporaryDirectory() as tmp:
        marker = Path(tmp) / "done.json"
        status, _proc = run_supervised(
            [sys.executable, "-c",
             "import json,sys; json.dump({'ok': True}, open(sys.argv[1], 'w'))", str(marker)],
            timeout=30, memory_limit=2 * 1024**3)
        assert status == "ok"
        assert json.loads(marker.read_text()) == {"ok": True}
