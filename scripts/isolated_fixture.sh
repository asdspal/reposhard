#!/bin/sh
# Copy a fixture directory into a fresh git repository with a local identity
# and fixed author and committer dates, commit it, and print the commit hash.
# Usage: sh scripts/isolated_fixture.sh <fixture-dir> <target-dir>
set -eu
SRC="$1"
DST="$2"
mkdir -p "$DST"
cp -r "$SRC/." "$DST/"
git -C "$DST" init -q -b main
git -C "$DST" add -A
GIT_AUTHOR_NAME=fixture GIT_AUTHOR_EMAIL=fixture@example.com \
GIT_COMMITTER_NAME=fixture GIT_COMMITTER_EMAIL=fixture@example.com \
GIT_AUTHOR_DATE="2026-01-01T00:00:00Z" GIT_COMMITTER_DATE="2026-01-01T00:00:00Z" \
    git -C "$DST" commit -q -m "fixture commit"
git -C "$DST" rev-parse HEAD
