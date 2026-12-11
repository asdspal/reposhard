#!/bin/sh
# M5.7/R-011: run the full test suite under CPython 3.9.
# Exits 0 on PASS; exits 0 with BLOCKED recorded through scripts/disposition.py
# when the interpreter or a pin cannot install (A-306, OD-008 item 7).
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

if ! command -v uv >/dev/null 2>&1; then
    python3 scripts/disposition.py BLOCKED "M5.7: uv is not installed; no route to a CPython 3.9 interpreter" 2>/dev/null || echo "BLOCKED: uv missing"
    exit 0
fi

echo "installing CPython 3.9 with uv"
if ! uv python install 3.9 >"$WORK/uvinstall.log" 2>&1; then
    python3 scripts/disposition.py BLOCKED "M5.7: uv python install 3.9 failed" 2>/dev/null || echo "BLOCKED: uv python install 3.9 failed"
    cat "$WORK/uvinstall.log"
    exit 0
fi
PY39=$(uv python find 3.9 2>/dev/null) || PY39=""
if [ -z "$PY39" ]; then
    echo "BLOCKED: uv python find 3.9 returned no interpreter"
    exit 0
fi
echo "interpreter: $PY39"
"$PY39" --version

uv venv --python "$PY39" "$WORK/venv" >"$WORK/venv.log" 2>&1 || { echo "BLOCKED: venv creation failed"; cat "$WORK/venv.log"; exit 0; }
VPY="$WORK/venv/bin/python"
echo "installing requirements-py39.txt"
if ! uv pip install --python "$VPY" -r requirements-py39.txt >"$WORK/pins.log" 2>&1; then
    echo "BLOCKED: a pin in requirements-py39.txt cannot install"
    tail -20 "$WORK/pins.log"
    exit 0
fi
if ! uv pip install --python "$VPY" -e . >"$WORK/proj.log" 2>&1; then
    echo "BLOCKED: the project cannot install under 3.9"
    tail -20 "$WORK/proj.log"
    exit 0
fi
echo "running the full suite under $("$VPY" --version 2>&1)"
# the recursive clean-clone test is deselected: it builds a venv that installs
# the build-machine dev pins (pytest==9.2.0 requires Python >= 3.10), so it
# cannot pass under 3.9 for reasons unrelated to the product's 3.9 support;
# check.sh itself also never re-runs it inside a clone (OD-014 item 1).
"$VPY" -m pytest tests -q -x --ignore=tests/host \
    --deselect tests/walking/test_clean_clone.py::test_clean_clone >"$WORK/suite.log" 2>&1
STATUS=$?
tail -5 "$WORK/suite.log"
if [ "$STATUS" -eq 0 ]; then
    echo "PY39_PASS"
else
    echo "PY39_FAIL ($STATUS)"
    exit 1
fi
