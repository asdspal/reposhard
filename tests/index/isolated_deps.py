"""Build an isolated git repository holding the deps fixture (M2.6, OD-011 item 2).

Two commits with fixed author and committer dates:
  commit 1: pkg/__init__.py, pkg/a.py, pkg/b.py, tests/test_a.py
  commit 2: pkg/c.py, pkg/d.py, pkg/e.py
Usage: python tests/index/isolated_deps.py <target-dir> -> prints the source commit.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "deps_fixture"
FIXTURE_FILES = json.loads((FIXTURE / "expected.json").read_text())["files"]

COMMIT_ONE = ["pkg/__init__.py", "pkg/a.py", "pkg/b.py", "tests/test_a.py"]
COMMIT_TWO = ["pkg/c.py", "pkg/d.py", "pkg/e.py"]

ENV = {
    "GIT_AUTHOR_NAME": "deps fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.com",
    "GIT_COMMITTER_NAME": "deps fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.com",
}


def build(target):
    target = Path(target)
    if target.exists():
        shutil.rmtree(str(target))
    target.mkdir(parents=True)
    for rel in FIXTURE_FILES:
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(FIXTURE / rel), str(dest))

    import os
    env = dict(os.environ)
    env.update(ENV)

    def git(*args, date=None):
        e = dict(env)
        if date:
            e["GIT_AUTHOR_DATE"] = date
            e["GIT_COMMITTER_DATE"] = date
        subprocess.run(["git", "-C", str(target)] + list(args), check=True,
                       capture_output=True, env=e)

    git("init", "-q", "-b", "main")
    for files, date, message in (
        (COMMIT_ONE, "2024-01-01T00:00:00Z", "commit one"),
        (COMMIT_TWO, "2024-01-02T00:00:00Z", "commit two"),
    ):
        for rel in files:
            git("add", rel)
        git("commit", "-q", "-m", message, date=date)
    commit = subprocess.run(
        ["git", "-C", str(target), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True, env=env).stdout.strip()
    return str(target), commit


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="rs-deps-src")
    path, commit = build(out)
    print(commit)
