"""Acceptance test for M0.10: clean-clone gate.

Copies the candidate working tree, uncommitted files included, into a temp
directory, commits it there, clones that temporary commit, creates the clone's
own .venv from the runtime and development pins, installs the project with
.venv/bin/python -m pip install -e . (OD-011 item 1), and runs
sh scripts/check.sh in the clone with REPOSHARD_CLEAN_CLONE_DEPTH=1
(OD-010 item 2).
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.mark.skipif(os.environ.get("REPOSHARD_CLEAN_CLONE_DEPTH"), reason="recursion guard")
def test_clean_clone():
    assert not os.environ.get("REPOSHARD_CLEAN_CLONE_DEPTH"), "recursion guard"
    work = Path(tempfile.mkdtemp())
    candidate = work / "candidate"
    shutil.copytree(
        str(ROOT),
        str(candidate),
        ignore=shutil.ignore_patterns(".venv", ".git", "__pycache__", "*.egg-info", ".pytest_cache", ".ruff_cache"),
    )
    env = dict(os.environ)
    env.update({
        "GIT_AUTHOR_NAME": "candidate",
        "GIT_AUTHOR_EMAIL": "candidate@example.com",
        "GIT_COMMITTER_NAME": "candidate",
        "GIT_COMMITTER_EMAIL": "candidate@example.com",
    })
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=str(candidate), check=True, env=env)
    subprocess.run(["git", "add", "-A"], cwd=str(candidate), check=True, env=env)
    subprocess.run(["git", "commit", "-q", "-m", "candidate"], cwd=str(candidate), check=True, env=env)
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=str(candidate), check=True,
        capture_output=True, text=True, env=env,
    ).stdout.strip()

    clone = work / "clone"
    subprocess.run(["git", "clone", "-q", str(candidate), str(clone)], check=True)
    subprocess.run([sys.executable, "-m", "venv", ".venv"], cwd=str(clone), check=True)
    pip = str(clone / ".venv" / "bin" / "pip")
    subprocess.run(
        [pip, "install", "-q", "relate-db==1.6.0", "tiktoken==0.14.0", "pytest==9.2.0", "ruff==0.16.8"],
        check=True,
    )
    subprocess.run(
        [str(clone / ".venv" / "bin" / "python"), "-m", "pip", "install", "-q", "-e", "."],
        cwd=str(clone), check=True,
    )
    clone_env = dict(os.environ)
    clone_env["REPOSHARD_CLEAN_CLONE_DEPTH"] = "1"
    proc = subprocess.run(
        ["sh", "scripts/check.sh"],
        cwd=str(clone),
        check=False,
        capture_output=True,
        text=True,
        env=clone_env,
    )
    print(proc.stdout[-3000:])
    print(proc.stderr[-2000:], file=sys.stderr)
    print("candidate commit:", commit)
    print("clone path:", clone)
    assert proc.returncode == 0, "check.sh failed in the clean clone"
