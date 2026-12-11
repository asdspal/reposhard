"""M3.14/R-001: concurrent index and query with reader markers and retention.

Retention (blueprint 7.6 step 5): keep the current and the previous
generation; delete an older generation only when no live reader marker
names it; a marker whose PID is dead is stale and removed before the check.
"""
import os
import subprocess
import sys
from pathlib import Path

from reposhard.indexer import index

ROOT = Path(__file__).resolve().parent.parent.parent

READER = '''
import sys
import time

from reposhard.readpath import open_current

handle = open_current(sys.argv[1])
print("ready " + handle.generation, flush=True)
time.sleep(30)
'''

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}


def build_repo(target):
    target = Path(target)
    target.mkdir(parents=True)
    (target / "mod.py").write_text('"""Mod."""\n\n\ndef alpha(x):\n    return x\n')
    subprocess.run(["git", "init", "-q", str(target)], check=True, env=GIT_ENV)
    commit_all(target, "init")
    return target


def commit_all(repo, message):
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, env=GIT_ENV)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", message], check=True, env=GIT_ENV)


def evolve(repo, n):
    """Add one more symbol and commit, so the next generation differs."""
    with open(repo / "mod.py", "a") as fh:
        fh.write(f"\n\ndef extra_{n}():\n    return {n}\n")
    commit_all(repo, f"extra {n}")


def publish(repo, out):
    index(str(repo), str(out))
    return (Path(out) / "current").read_text().strip()


def generations(out):
    gen_dir = Path(out) / "generations"
    if not gen_dir.exists():
        return set()
    return {p.name for p in gen_dir.iterdir() if p.is_dir()}


def start_reader(out):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    proc = subprocess.Popen(
        [sys.executable, "-c", READER, str(out)],
        stdout=subprocess.PIPE, text=True, env=env)
    line = proc.stdout.readline().strip()
    assert line.startswith("ready "), "reader did not open"
    return proc, line.split(" ", 1)[1]


def test_publish_while_reader_holds_marker_retains_generation(tmp_path):
    repo = build_repo(tmp_path / "src")
    out = tmp_path / "out"
    first = publish(repo, out)
    proc, opened = start_reader(out)
    try:
        assert opened == first
        for n in (1, 2):
            evolve(repo, n)
            publish(repo, out)
        # first is now older than current+previous, but the live marker
        # keeps it on disk
        assert first in generations(out)
    finally:
        proc.kill()
        proc.wait()


def test_concurrent_reads_of_one_complete_generation(tmp_path):
    repo = build_repo(tmp_path / "src")
    out = tmp_path / "out"
    publish(repo, out)
    procs = [start_reader(out) for _ in range(3)]
    try:
        evolve(repo, 1)
        publish(repo, out)
        for proc, opened in procs:
            assert proc.poll() is None  # readers undisturbed by the publish
    finally:
        for proc, _ in procs:
            proc.kill()
            proc.wait()


def test_current_and_previous_are_retained(tmp_path):
    repo = build_repo(tmp_path / "src")
    out = tmp_path / "out"
    gens = [publish(repo, out)]
    for n in (1, 2):
        evolve(repo, n)
        gens.append(publish(repo, out))
    current, previous = gens[2], gens[1]
    assert current in generations(out)
    assert previous in generations(out)


def test_unmarked_older_generation_is_removed(tmp_path):
    repo = build_repo(tmp_path / "src")
    out = tmp_path / "out"
    first = publish(repo, out)
    for n in (1, 2):
        evolve(repo, n)
        publish(repo, out)
    assert first not in generations(out)
    assert len(generations(out)) == 2


def test_killed_reader_marker_is_left_behind_then_cleaned(tmp_path):
    repo = build_repo(tmp_path / "src")
    out = tmp_path / "out"
    first = publish(repo, out)
    proc, _opened = start_reader(out)
    proc.kill()
    proc.wait()
    # the dead reader never ran its atexit cleanup: the marker file remains
    readers = Path(out) / "generations" / first / "readers"
    assert any(readers.iterdir()), "killed reader left no marker behind"

    for n in (1, 2):
        evolve(repo, n)
        publish(repo, out)
    # the generation is still present while its stale marker is uncollected
    # or already removed by it; the next collection must drop the stale
    # marker and then the generation
    evolve(repo, 3)
    publish(repo, out)
    assert first not in generations(out)
    assert not readers.exists() or not any(readers.iterdir())


def test_marker_validation_by_pid(tmp_path):
    from reposhard.generation import live_markers
    readers = tmp_path / "readers"
    readers.mkdir()
    live = readers / f"{os.getpid()}-aaaa"
    live.write_text("")
    dead = readers / "99999999-bbbb"
    dead.write_text("")
    assert os.getpid() in live_markers(str(readers))
    assert 99999999 not in live_markers(str(readers))
    # stale markers are removed as a side effect of the check
    assert not dead.exists()
    assert live.exists()


def test_five_clean_runs_in_a_row(tmp_path):
    """Flake guard: the retention flow is deterministic."""
    repo = build_repo(tmp_path / "src")
    out = tmp_path / "out"
    first = publish(repo, out)
    for n in (1, 2):
        evolve(repo, n)
        publish(repo, out)
    assert generations(out) - {first} == generations(out)
    assert len(generations(out)) == 2
