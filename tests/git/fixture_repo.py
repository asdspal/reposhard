"""Fixture repository builder (M1.1).

Builds a git repository with fixed author and committer dates so commit ids
are stable across runs: one rename, one deletion, one merge, one 51-file
commit, one 50-file commit, and single-file commits. Follows the toy history
of 1_blueprint/spikes/evolution_rules_check.py, plus the 50-file boundary
commit.
"""

import os
import subprocess

FIXED_ENV = {
    "GIT_AUTHOR_NAME": "fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_NAME": "fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
}

BODY_B = "def b_fn():\n    return 'b' * 10\n" * 4  # identical text after the move, so git sees a rename


def _env():
    env = dict(os.environ)
    env.update(FIXED_ENV)
    return env


def git(repo, *args):
    subprocess.run(
        ["git", "-C", str(repo)] + list(args),
        check=True,
        capture_output=True,
        text=True,
        env=_env(),
    )


def write(repo, rel, text):
    path = os.path.join(str(repo), rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


def commit(repo, msg):
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "-q", "--allow-empty", "-m", msg)


def build_fixture_repo(repo):
    """Build the fixture repository at repo. Returns the path."""
    repo = str(repo)
    os.makedirs(repo, exist_ok=True)
    git(repo, "init", "-q", "-b", "main")
    write(repo, "a.py", "def a_fn():\n    return 1\n")
    write(repo, "b.py", BODY_B)
    write(repo, "c.py", "def c_fn():\n    return 3\n")
    commit(repo, "c1")
    write(repo, "a.py", "def a_fn():\n    return 2\n")
    write(repo, "b.py", BODY_B + "# touch\n")
    commit(repo, "c2")
    os.makedirs(os.path.join(repo, "lib"), exist_ok=True)
    os.rename(os.path.join(repo, "b.py"), os.path.join(repo, "lib", "b.py"))
    write(repo, "a.py", "def a_fn():\n    return 3\n")
    commit(repo, "c3")
    write(repo, "a.py", "def a_fn():\n    return 4\n")
    write(repo, "lib/b.py", BODY_B + "# touch 2\n")
    write(repo, "c.py", "def c_fn():\n    return 5\n")
    commit(repo, "c4")
    os.remove(os.path.join(repo, "c.py"))
    commit(repo, "c5")
    git(repo, "checkout", "-q", "-b", "side")
    write(repo, "side.txt", "side\n")
    commit(repo, "side")
    git(repo, "checkout", "-q", "main")
    write(repo, "main.txt", "main\n")
    commit(repo, "main-change")
    git(repo, "merge", "-q", "--no-ff", "-m", "m1", "side")
    for i in range(51):
        write(repo, "bulk/f{:02d}.txt".format(i), "bulk {}\n".format(i))
    commit(repo, "c6-bulk51")
    for i in range(50):
        write(repo, "mid/g{:02d}.txt".format(i), "mid {}\n".format(i))
    commit(repo, "c6b-bulk50")
    write(repo, "a.py", "def a_fn():\n    return 7\n")
    commit(repo, "c7")
    return repo
