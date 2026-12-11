"""T-017 at the tool boundary (OD-014 item 3): no response key carries a
function body or full function source; every signature equals the AST-derived
declaration."""
import ast
import subprocess
import sys
from pathlib import Path

import pytest

from reposhard.bodyguard import permitted_declaration
from reposhard.tools.blast import reposhard_blast_radius
from reposhard.tools.hidden import reposhard_hidden_coupling
from reposhard.tools.orient import reposhard_orient

ROOT = Path(__file__).resolve().parent.parent.parent

MOD = '''"""Module docstring."""


def alpha(x, y):
    """Alpha docs."""
    z = x + y
    return z


def beta():
    """Beta docs."""
    value = alpha(1, 2)
    return value
'''

TEST_MOD = '''def test_alpha():
    assert alpha(1, 2) == 3
'''


def build_repo(target):
    target = Path(target)
    (target / "pkg").mkdir(parents=True)
    (target / "tests").mkdir(parents=True)
    (target / "pkg" / "mod.py").write_text(MOD)
    (target / "tests" / "test_mod.py").write_text(TEST_MOD)
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    subprocess.run(["git", "init", "-q", str(target)], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "commit", "-qm", "init"], check=True, env=env)
    return target


@pytest.fixture()
def indexed(tmp_path):
    src = build_repo(tmp_path / "src")
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), check=False)
    assert proc.returncode == 0, proc.stderr
    return str(out)


def all_strings(obj, path=()):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from all_strings(v, path + (str(k),))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from all_strings(v, path + (str(i),))


BODY_FRAGMENTS = ["z = x + y", "return z", "value = alpha(1, 2)", "return value", "assert alpha"]


def check_no_body(env):
    for path, s in all_strings(env):
        for frag in BODY_FRAGMENTS:
            assert frag not in s, f"body fragment {frag!r} under {path}"
        assert "\n" not in s or "signature" not in path[-1], f"multi-line value under {path}"


def test_no_body_in_any_tool_response(indexed):
    for env in (
        reposhard_orient(indexed, "alpha beta mod", 20),
        reposhard_hidden_coupling(indexed, "pkg/mod.py", 0.0),
    ):
        check_no_body(env)
    # blast on a seed resolved through orient
    orient = reposhard_orient(indexed, "alpha", 5)
    api = next(r for r in orient["rows"] if r["row_kind"] == "PublicAPI")
    blast = reposhard_blast_radius(indexed, api["row_id"], 3)
    check_no_body(blast)
    check_no_body(reposhard_blast_radius(indexed, "py:pkg/mod.py:nope:function:00000000", 1))
    check_no_body(reposhard_orient(indexed, "", 5))


def test_signatures_equal_ast_declarations(indexed):
    tree = ast.parse(MOD)
    expected = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            expected[node.name] = permitted_declaration(node)
    orient = reposhard_orient(indexed, "alpha beta", 20)
    for row in orient["rows"]:
        if row["row_kind"] == "PublicAPI" and row["name"] in expected:
            assert row["signature"] == expected[row["name"]], row["name"]
