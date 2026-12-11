"""M3.13/R-016: EXPLAIN plan shape for each tool query.

Every statement whose pattern traverses a relationship must plan with an
Expand operator (module_row may use the optional-expand variant); a pure
property lookup must not. The stub case shows the check discriminates
(OD-014 item 4): a property-only lookup on a traversal pattern fails the
assertion.

Contract reading: blueprint section 17 asks for Expand in each tool query
shape; seed lookups (seed_symbol, FILE_EXISTS) are pure property lookups
whose pattern contains no relationship, so the Expand assertion applies to
exactly the statements with a relationship pattern and the negative
assertion pins the lookups.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from reposhard.plancheck import plan_operators
from reposhard.statements import STATEMENTS
from reposhard.store import open_store
from reposhard.tools.hidden import FILE_EXISTS, HIDDEN_STATEMENT
from reposhard.tools.orient import ORIENT_QUERY_SHAPES

ROOT = Path(__file__).resolve().parent.parent.parent

TRAVERSAL = {
    "orient:public_api": (ORIENT_QUERY_SHAPES["public_api"], {}),
    "orient:module_row": (ORIENT_QUERY_SHAPES["module"], {}),
    "blast:seed_file": (STATEMENTS["seed_file"], {"sid": "x"}),
    "blast:calls_into": (STATEMENTS["calls_into"], {"xid": "x"}),
    "blast:imports_into": (STATEMENTS["imports_into"], {"xpath": "x"}),
    "blast:decl": (STATEMENTS["decl"], {"cid": "x"}),
    "blast:tested_by": (STATEMENTS["tested_by"], {"sid": "x"}),
    "blast:candidates": (STATEMENTS["candidates"], {"qname": "x", "path": "x"}),
    "hidden:neighbours": (HIDDEN_STATEMENT, {"path": "x"}),
}

LOOKUPS = {
    "blast:seed_symbol": (STATEMENTS["seed_symbol"], {"sid": "x"}),
    "hidden:file_exists": (FILE_EXISTS, {"path": "x"}),
}


def shard_for(name):
    if name.startswith("orient"):
        return "skeleton.rl"
    if name.startswith("hidden"):
        return "evolution.rl"
    return "deps.rl"


@pytest.fixture(scope="module")
def conns():
    """One small indexed shard to plan against; EXPLAIN does not need data."""
    tmp = tempfile.mkdtemp()
    src = Path(tmp) / "src"
    src.mkdir()
    (src / "mod.py").write_text('"""Mod."""\n\n\ndef alpha(x):\n    return x\n')
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    subprocess.run(["git", "init", "-q", str(src)], check=True, env=env)
    subprocess.run(["git", "-C", str(src), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(src), "commit", "-qm", "init"], check=True, env=env)
    out = Path(tmp) / "out"
    subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), check=True)
    generation = (out / "current").read_text().strip()
    gen = out / "generations" / generation
    stores = {name: open_store(str(gen / name), read_only=True)
              for name in ("skeleton.rl", "deps.rl", "evolution.rl")}
    yield stores
    for store in stores.values():
        store.close()
    shutil.rmtree(tmp, ignore_errors=True)


def has_expand(operators):
    return any("Expand" in op for op in operators)


@pytest.mark.parametrize("name", sorted(TRAVERSAL))
def test_traversal_shapes_plan_with_expand(conns, name):
    statement, params = TRAVERSAL[name]
    operators = plan_operators(conns[shard_for(name)], statement, params)
    assert has_expand(operators), f"{name}: no Expand in {operators}"


@pytest.mark.parametrize("name", sorted(LOOKUPS))
def test_pure_lookups_have_no_expand(conns, name):
    statement, params = LOOKUPS[name]
    operators = plan_operators(conns[shard_for(name)], statement, params)
    assert not has_expand(operators), f"{name}: unexpected Expand in {operators}"


def test_the_check_discriminates(conns):
    """A property-only stub answering the public_api shape without a
    traversal fails the same assertion, so the check is not vacuous."""
    stub = "MATCH (api:PublicAPI) RETURN api.id AS row_id LIMIT 5000"
    operators = plan_operators(conns["skeleton.rl"], stub, {})
    assert not has_expand(operators)


def test_operators_are_recorded(conns):
    """The operator list per shape is stable enough to record in evidence."""
    for name in sorted(TRAVERSAL):
        statement, params = TRAVERSAL[name]
        operators = plan_operators(conns[shard_for(name)], statement, params)
        assert operators, name
