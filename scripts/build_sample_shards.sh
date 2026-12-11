#!/bin/sh
# M5.1: build the sample shards for psf/requests at the pinned commit.
# Clones the pinned repository into a temp directory, verifies the checkout
# SHA before indexing (a clone without the pinned checkout would build
# different counts), and runs python -m reposhard index into shards/.
set -eu

PIN=76dfda3dbbe33933fa68700320ad889a3b97aa6a
ROOT=$(cd "$(dirname "$0")/.." && pwd)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

if [ -d /tmp/requests-76dfda3/.git ]; then
    echo "reusing the pinned clone at /tmp/requests-76dfda3"
    cp -r /tmp/requests-76dfda3 "$WORK/requests"
else
    git clone -q https://github.com/psf/requests "$WORK/requests"
fi
cd "$WORK/requests"
git checkout -q "$PIN"
ACTUAL=$(git rev-parse HEAD)
if [ "$ACTUAL" != "$PIN" ]; then
    echo "pin mismatch: $ACTUAL != $PIN" >&2
    exit 1
fi
echo "checkout verified at $PIN"

mkdir -p "$ROOT/shards"
rm -rf "$ROOT/shards/generations" "$ROOT/shards/current" "$ROOT/shards/tmp-"*
"$ROOT/.venv/bin/python" -m reposhard index "$WORK/requests" --out "$ROOT/shards"
echo "sample shards written under $ROOT/shards"
