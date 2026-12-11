"""Acceptance test for M1.7: shallow clones report shallow true and depth 1;
a full clone reports shallow false. git clone --depth needs a file:// URL for
a local repository; a plain path ignores the depth.
"""

import subprocess

from reposhard.git_history import history_depth, is_shallow
from tests.git.fixture_repo import build_fixture_repo


def clone(url, dst, *extra):
    subprocess.run(
        ["git", "clone", "-q"] + list(extra) + [url, str(dst)],
        check=True,
        capture_output=True,
    )


def test_shallow_and_full_clones(tmp_path):
    repo = build_fixture_repo(tmp_path / "fixture")
    shallow = tmp_path / "shallow"
    full = tmp_path / "full"
    clone("file://" + str(repo), shallow, "--depth", "1")
    clone("file://" + str(repo), full)
    assert is_shallow(shallow) is True
    assert history_depth(shallow) == 1
    assert is_shallow(full) is False
    assert history_depth(full) > 1
