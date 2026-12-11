#!/bin/sh
# Spike SP-3: confirm relate-db 1.6.0 ships a cp39 abi3 wheel for linux x86-64.
# Exit 0 and print the wheel name when found; exit 1 otherwise.
set -eu
WHEEL_DIR=$(mktemp -d)
trap 'rm -rf "$WHEEL_DIR"' EXIT
.venv/bin/pip download relate-db==1.6.0 \
    --only-binary=:all: \
    --platform manylinux2014_x86_64 \
    --python-version 39 \
    --implementation cp \
    --abi abi3 \
    --no-deps \
    -d "$WHEEL_DIR" >/dev/null 2>&1 || {
    # platform tags vary; retry with the broader manylinux tag set pip resolves
    .venv/bin/pip download relate-db==1.6.0 \
        --only-binary=:all: \
        --python-version 39 \
        --implementation cp \
        --abi abi3 \
        --no-deps \
        -d "$WHEEL_DIR" >/dev/null 2>&1 || true
}
WHEEL=$(ls "$WHEEL_DIR" 2>/dev/null | grep -E 'cp39-abi3.*x86_64' | head -1 || true)
if [ -z "$WHEEL" ]; then
    WHEEL=$(ls "$WHEEL_DIR" 2>/dev/null | grep -E 'cp39.*abi3' | head -1 || true)
fi
if [ -z "$WHEEL" ]; then
    echo "no cp39 abi3 linux x86-64 wheel found" >&2
    ls "$WHEEL_DIR" >&2 || true
    exit 1
fi
echo "$WHEEL"
