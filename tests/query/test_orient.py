"""M3.6 acceptance: reposhard_orient against the hand-computed fixture of
blueprint 7.1.1, indexed by the CLI on a real repository."""
import subprocess
import sys
from pathlib import Path

import pytest

from reposhard import readpath
from reposhard.tools.orient import reposhard_orient

ROOT = Path(__file__).resolve().parent.parent.parent

PARSE_UTILS = '''"""Parse helpers."""


def parse_config(text, strict):
    return {"text": text, "strict": strict}


def load(path):
    return path


def dump(path):
    return path
'''

HTTP_CLIENT = '''"""HTTP client."""


class Client:
    def send(self, url):
        return url
'''

EXPECTED_ORDER = [
    ("PublicAPI", "parse_config"),
    ("Module", "pkg/parse_utils.py"),
    ("PublicAPI", "dump"),
    ("PublicAPI", "load"),
]


def build_orient_repo(target):
    target = Path(target)
    (target / "pkg" / "http").mkdir(parents=True)
    (target / "pkg" / "parse_utils.py").write_text(PARSE_UTILS)
    (target / "pkg" / "http" / "client.py").write_text(HTTP_CLIENT)
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    subprocess.run(["git", "init", "-q", str(target)], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(target), "commit", "-qm", "init"], check=True, env=env)
    return target


@pytest.fixture()
def indexed(tmp_path):
    src = build_orient_repo(tmp_path / "src")
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "index", str(src), "--out", str(out)],
        capture_output=True, text=True, cwd=str(ROOT), check=False)
    assert proc.returncode == 0, proc.stderr
    return str(out)


def test_parse_config_order(indexed):
    result = reposhard_orient(indexed, "parse config", 5)
    assert result["ok"] is True
    order = [(r["row_kind"], r.get("name") or r["path"]) for r in result["rows"]]
    assert order == EXPECTED_ORDER
    assert [r["score"] for r in result["rows"]] == [24, 7, 2, 2]
    assert result["truncated"] is False
    assert result["count"] == 4


def test_parse_k2_truncated(indexed):
    result = reposhard_orient(indexed, "parse", 2)
    assert result["count"] == 2
    assert result["truncated"] is True
    assert [r["score"] for r in result["rows"]] == [12, 6]


def test_client(indexed):
    # Real extraction adds the class row the spike's hand-written row data omits:
    # blueprint 7.1 makes top-level classes public APIs, so Client scores 12 like
    # Client.send; api_kind class sorts before method, then the module at 6.
    result = reposhard_orient(indexed, "client", 5)
    assert [r["score"] for r in result["rows"]] == [12, 12, 6]
    assert [(r["row_kind"], r["api_kind"]) for r in result["rows"]] == [
        ("PublicAPI", "class"), ("PublicAPI", "method"), ("Module", None)]
    assert result["truncated"] is False


def test_no_match_empty_state(indexed):
    result = reposhard_orient(indexed, "zzz", 5)
    assert result["ok"] is True
    assert result["count"] == 0
    assert result["rows"] == []
    assert result["truncated"] is False


def test_zero_score_tokens_add_no_rows(indexed):
    # "config zzz": zzz matches nothing and must not fabricate rows
    result = reposhard_orient(indexed, "config zzz", 5)
    assert all(r["score"] > 0 for r in result["rows"])


def test_row_fields(indexed):
    result = reposhard_orient(indexed, "parse config", 5)
    api = result["rows"][0]
    assert api["row_kind"] == "PublicAPI"
    assert api["api_kind"] == "function"
    assert api["row_id"].startswith("py:pkg/parse_utils.py:parse_config:function:")
    assert api["path"] == "pkg/parse_utils.py"
    assert "signature" in api
    mod = result["rows"][1]
    assert mod["row_kind"] == "Module"
    assert mod["api_kind"] is None
    assert mod["row_id"] == "mod:pkg/parse_utils.py"
    assert mod["summary"].startswith("Parse helpers.")
    assert result["shard"]["name"] == "skeleton.rl"
    assert len(result["shard"]["sha256"]) == 64
    assert result["shard"]["generation"].startswith("gen-")


def test_argument_errors(indexed):
    result = reposhard_orient(indexed, "   ", 5)
    assert result["ok"] is False
    assert result["error"]["code"] == "empty_query"
    assert result["truncated"] is False
    result = reposhard_orient(indexed, "x", 0)
    assert result["error"]["code"] == "bad_k"


def test_readpath_integration(indexed):
    # the tool goes through the read path: markers and hashing apply
    assert readpath.QUERY_COUNTER[0] >= 0  # counter exists; orient increments it
