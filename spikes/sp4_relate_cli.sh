#!/bin/sh
# Spike SP-4: find a relate CLI that has the clone command with a JSON checkpoint.
#
# Checks the relate-db 1.6.0 wheel for a console script, records the npm
# @relate/relate-wasm@1.6.0 version, installs the native relate CLI through the
# official installer into an isolated HOME, and reproduces the
# clone --to-snapshot-format json check on it (OD-014 item 10). The
# operator-host binary /home/pauli/.local/bin/relate is an observation only and
# never counts as this step's result.
#
# Exit 0 with the CLI name and version printed on PASS. A CLI that cannot be
# installed or reproduced records DISPOSITION M0.8 BLOCKED through
# scripts/disposition.py and exits 0 (OD-005 item 2, OD-012 item 13).

set -eu

EVDIR=/home/pauli/wspace/devpost/neo4j/.kiro/contest/reposhard/3_implementation/plan/evidence
EVIDENCE="$EVDIR/M0.8.txt"
mkdir -p "$EVDIR"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

echo "== 1. relate-db wheel console scripts =="
if ls .venv/bin/relate 2>/dev/null; then
    echo "unexpected: wheel ships a relate script"
else
    echo "relate-db 1.6.0 wheel installs no relate console script (OD-008 item 3)"
fi
.venv/bin/pip show relate-db 2>/dev/null | grep -E '^(Name|Version)'

echo "== 2. npm @relate/relate-wasm@1.6.0 =="
npm view @relate/relate-wasm@1.6.0 version 2>/dev/null || echo "npm view failed"

echo "== 3. operator-host binary (observation only, OD-014 item 10) =="
if [ -x /home/pauli/.local/bin/relate ]; then
    /home/pauli/.local/bin/relate --version 2>/dev/null | head -1 || true
else
    echo "no operator-host binary present"
fi

echo "== 4. install the native CLI into an isolated HOME =="
SP4HOME="$WORK/home"
mkdir -p "$SP4HOME"
if ! HOME="$SP4HOME" sh -c 'curl -sSfL https://relatedb.ai/install.sh | bash' >"$WORK/install.log" 2>&1; then
    echo "installer failed; log:"
    cat "$WORK/install.log"
    .venv/bin/python scripts/disposition.py "$EVIDENCE" M0.8 BLOCKED "relate CLI installer failed; R-024 viewer clone path unverified"
    exit 0
fi
CLI="$SP4HOME/.local/bin/relate"
if [ ! -x "$CLI" ]; then
    .venv/bin/python scripts/disposition.py "$EVIDENCE" M0.8 BLOCKED "installer produced no relate binary"
    exit 0
fi
echo "installed: $CLI"
"$CLI" --version | head -1

echo "== 5. clone --help shows --to-snapshot-format =="
"$CLI" clone --help 2>&1 | grep -q -- '--to-snapshot-format' && echo "clone --help lists --to-snapshot-format" || {
    .venv/bin/python scripts/disposition.py "$EVIDENCE" M0.8 BLOCKED "clone --help lacks --to-snapshot-format"
    exit 0
}

echo "== 6. JSON-checkpoint clone of a fixture store =="
FIXTURE="$WORK/fixture"
mkdir -p "$FIXTURE"
.venv/bin/python - "$FIXTURE" <<'PYEOF'
import os
import sys

import relate

path = os.path.join(sys.argv[1], "source.rl")
if os.path.exists(path):
    os.remove(path)
db = relate.connect(path)
db.execute("CREATE (:Module {path: 'pkg/a.py', summary: 'alpha'})")
db.execute("CREATE (:Module {path: 'pkg/b.py', summary: 'beta'})")
db.execute("MATCH (a:Module {path: 'pkg/a.py'}), (b:Module {path: 'pkg/b.py'}) "
           "CREATE (b)-[:DEPENDS_ON {weight: 1}]->(a)")
db.close()
print("fixture store written")
PYEOF

if ! "$CLI" clone --to-snapshot-format json "$FIXTURE/source.rl" "$FIXTURE/cloned.rl" >"$WORK/clone.log" 2>&1; then
    echo "clone failed:"
    cat "$WORK/clone.log"
    .venv/bin/python scripts/disposition.py "$EVIDENCE" M0.8 BLOCKED "clone --to-snapshot-format json failed on the installed CLI"
    exit 0
fi
[ -f "$FIXTURE/cloned.rl" ] && echo "cloned.rl written ($(stat -c %s "$FIXTURE/cloned.rl") bytes, source $(stat -c %s "$FIXTURE/source.rl") bytes)"

.venv/bin/python - "$FIXTURE" <<'PYEOF'
import sys

import relate

db = relate.connect(sys.argv[1] + "/cloned.rl", read_only=True)
rows = list(db.execute("MATCH (m:Module) RETURN m.path AS p ORDER BY p"))
edges = list(db.execute("MATCH ()-[r:DEPENDS_ON]->() RETURN count(r) AS c"))[0]["c"]
db.close()
assert rows == [{"p": "pkg/a.py"}, {"p": "pkg/b.py"}], rows
assert edges == 1, edges
print("clone round trip: 2 Module rows, 1 DEPENDS_ON edge read back")
data = open(sys.argv[1] + "/cloned.rl", "rb").read()
print("json codec markers present in bundle:", data.count(b"{") > 0)
PYEOF

echo "SP4_CLI=PASS cli=$CLI version=$("$CLI" --version | head -1)"
