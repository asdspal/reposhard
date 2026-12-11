#!/bin/sh
# M5.5/R-027: print the first commit date and fail when it is before 2026-11-11.
# Uses the earliest commit reachable from HEAD, so a squashed history cannot
# hide behind a later first line.
set -eu
FIRST=$(git log --reverse --format=%aI | head -1)
echo "first commit date: $FIRST"
CUTOFF="2026-11-11"
if [ "$(printf '%s\n%s\n' "$CUTOFF" "$FIRST" | sort | head -1)" != "$CUTOFF" ]; then
    echo "first commit $FIRST is before $CUTOFF" >&2
    exit 1
fi
echo "start date check: PASS"
