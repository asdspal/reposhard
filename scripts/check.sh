#!/bin/sh
# Local gate (M0.10). Runs in the build repository or in a clean clone.
# 1. editable install (OD-011 item 1)
# 2. ruff check
# 3. pytest -rs, never re-running the clone test or the publication test, every
#    skip printing its reason (OD-014 item 1)
# 4. collection guard: pytest --collect-only must list nothing under tests/fixtures
#    (OD-015 item 1)
# 5. walking-skeleton index of a fresh isolated fixture copy in a temp directory
#    (OD-007 item 2, OD-012 item 13, OD-015 item 3)
set -eu

echo "== editable install =="
.venv/bin/python -m pip install -q -e .

echo "== ruff =="
.venv/bin/ruff check src tests

echo "== pytest =="
.venv/bin/python -m pytest -rs \
    --ignore=tests/walking/test_clean_clone.py \
    --ignore=tests/docs/test_publication.py \
    -q

echo "== collection guard =="
if .venv/bin/python -m pytest tests --collect-only -q | grep -E '^tests/fixtures.*::'; then
    echo "FAIL: pytest collects paths under tests/fixtures" >&2
    exit 1
fi
echo "collection guard: no tests/fixtures items"

echo "== walking skeleton index =="
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
sh scripts/isolated_fixture.sh tests/fixtures/tiny "$W/tiny" >/dev/null
.venv/bin/python -m reposhard index "$W/tiny" --out "$W/out"
GEN=$(cat "$W/out/current")
for f in skeleton.rl deps.rl evolution.rl manifest.json; do
    [ -f "$W/out/generations/$GEN/$f" ] || { echo "FAIL: missing $f in $GEN" >&2; exit 1; }
done
echo "walking skeleton: generation $GEN complete behind the current pointer"
echo "CHECK_PASS"
