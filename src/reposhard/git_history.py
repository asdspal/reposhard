"""Git history reading (M1.2-M1.3, M1.7).

Ported from 1_blueprint/spikes/evolution_rules_check.py (S-9 PASS): the
included-commit rules of blueprint 7.2. A commit's file set is normalized to
HEAD paths through the rename map; renames are followed across chains.
"""

import subprocess

MAX_FILES = 50


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo)] + list(args),
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def head_files(repo):
    return set(git(repo, "ls-files").splitlines())


def read_history(repo):
    """Read the non-merge history of repo.

    Returns (commits, included, alias) where commits is a list of file sets in
    reverse chronological order (normalized to HEAD paths), included is the
    subset touching at most MAX_FILES files, and alias maps each renamed old
    path to its replacement.
    """
    log = git(repo, "log", "--no-merges", "--name-status", "-M", "--format=__C__%H")
    alias = {}

    def resolve(p):
        seen = set()
        while p in alias and p not in seen:
            seen.add(p)
            p = alias[p]
        return p

    commits, cur = [], None
    for line in log.splitlines():
        if line.startswith("__C__"):
            if cur is not None:
                commits.append(cur)
            cur = set()
            continue
        if not line.strip() or cur is None:
            continue
        parts = line.split("\t")
        if parts[0][:1] in ("R", "C"):
            old, new = parts[1], parts[2]
            new_r = resolve(new)
            if parts[0][:1] == "R" and old != new:
                alias[old] = new_r
            cur.add(new_r)
        else:
            cur.add(resolve(parts[1]))
    if cur is not None:
        commits.append(cur)
    included = [c for c in commits if len(c) <= MAX_FILES]
    return commits, included, alias


def included_commits(repo):
    """The included commit file-sets: non-merge, at most 50 files each."""
    _, included, _ = read_history(repo)
    return included


def normalize_to_head(included, head_paths):
    """Map the included history onto HEAD paths (M1.3).

    included is the list of normalized commit file-sets from read_history.
    Returns a dict path -> exists_at_head for every path that appears in any
    included commit. A file deleted at HEAD keeps its node with
    exists_at_head false.
    """
    table = {}
    for files in included:
        for path in files:
            if path not in table:
                table[path] = path in head_paths
    return table


def is_shallow(repo):
    """True when repo is a shallow clone (R-021)."""
    return git(repo, "rev-parse", "--is-shallow-repository").strip() == "true"


def history_depth(repo):
    """Number of commits reachable from HEAD (R-021)."""
    return int(git(repo, "rev-list", "--count", "HEAD").strip())
