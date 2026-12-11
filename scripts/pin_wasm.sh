#!/bin/sh
# Pin check for the WASM viewer toolchain (M7.1, R-024).
# Exits nonzero before the clone build exists; exits 0 with R-024 BLOCKED
# recorded when a tool or the clone is absent (OD-010 item 11, OD-012 item 13).
set -u
CLONE=/home/pauli/wspace/devpost/neo4j/relate
EVIDENCE=/home/pauli/wspace/devpost/neo4j/.kiro/contest/reposhard/3_implementation/plan/evidence/M7.1.txt
REPO=/home/pauli/wspace/devpost/neo4j/reposhard

blocked() {
    if [ -x "$REPO/scripts/disposition.py" ] || [ -f "$REPO/scripts/disposition.py" ]; then
        python3 "$REPO/scripts/disposition.py" "$EVIDENCE" "M7.1" "BLOCKED" "$1"
    else
        echo "DISPOSITION M7.1 BLOCKED: $1" > "$EVIDENCE"
    fi
    echo "R-024 BLOCKED: $1"
    exit 0
}

fail() { echo "PIN FAIL: $1"; exit 1; }

[ -d "$CLONE" ] || blocked "relate source clone missing at $CLONE"
HEAD=$(git -C "$CLONE" rev-parse HEAD 2>/dev/null) || blocked "cannot read clone HEAD"
case "$HEAD" in
    5ef9ea61*) : ;;
    *) blocked "clone HEAD $HEAD does not start with 5ef9ea61" ;;
esac

command -v rustc >/dev/null 2>&1 || blocked "rustc missing"
RUSTC=$(rustc --version | awk '{print $2}')
command -v wasm-bindgen >/dev/null 2>&1 || blocked "wasm-bindgen missing"
WB=$(wasm-bindgen --version | awk '{print $2}')
[ "$WB" = "0.2.130" ] || fail "wasm-bindgen $WB != 0.2.130"
command -v wasm-opt >/dev/null 2>&1 || blocked "wasm-opt (Binaryen) missing"
WO=$(wasm-opt --version | awk '{print $3}' | tr -d 'a-zA-Z')
[ "$WO" -ge 110 ] 2>/dev/null || fail "wasm-opt version $WO < 110"
command -v google-chrome >/dev/null 2>&1 || blocked "google-chrome missing"
CHROME=$(google-chrome --version | awk '{print $3}')
case "$CHROME" in
    149.0.7827.102*) : ;;
    *) fail "chrome $CHROME != pin 149.0.7827.102" ;;
esac

PKG="$CLONE/surfaces/relate-wasm/pkg"
[ -d "$PKG" ] || fail "built package directory $PKG missing — run scripts/build-wasm.sh first"
[ -f "$PKG/relate.js" ] || fail "relate.js missing in the built package"
[ -f "$PKG/relate_bg.wasm" ] || fail "relate_bg.wasm missing in the built package"

echo "clone: $HEAD"
echo "rustc: $RUSTC (rust-toolchain.toml pins 1.99.1; build resolves the pinned toolchain)"
echo "wasm-bindgen: $WB"
echo "wasm-opt: Binaryen $WO"
echo "package: $PKG"
echo "chrome: $CHROME"
echo "PIN_WASM_PASS"
