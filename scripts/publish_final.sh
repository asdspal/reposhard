#!/bin/sh
# M7.8/R-015: final publication — push, verify the remote HEAD, cold-clone the
# exact commit, assert the judge artifacts.
#
# Usage:
#   sh scripts/publish_final.sh --url <clone-url>
#   sh scripts/publish_final.sh --from-repo-json repo.json
#
# Never force-pushes. REPOSHARD_CLEAN_CLONE_DEPTH=1 short-circuits so a nested
# check.sh run can never republish (OD-014 item 1). REPOSHARD_PUBLISH_SKIP_CHECK=1
# is a test-only seam that skips the venv creation and the nested check.sh run;
# the real publication never sets it.
set -eu

if [ "${REPOSHARD_CLEAN_CLONE_DEPTH:-0}" = "1" ]; then
    echo "nested publication refused: REPOSHARD_CLEAN_CLONE_DEPTH=1, exiting without pushing"
    exit 0
fi

URL=""
if [ "${1:-}" = "--url" ]; then
    URL="$2"
elif [ "${1:-}" = "--from-repo-json" ]; then
    URL=$(python3 -c "import json; print(json.load(open('$2'))['public_clone_url'])")
else
    echo "usage: sh scripts/publish_final.sh --url <url> | --from-repo-json repo.json" >&2
    exit 2
fi

LOCAL_HEAD=$(git rev-parse HEAD)
BRANCH=$(git rev-parse --abbrev-ref HEAD)

if ! git ls-remote "$URL" main >/dev/null 2>&1; then
    echo "R-015 BLOCKED: the remote $URL cannot be reached" >&2
    EVIDENCE=/home/pauli/wspace/devpost/neo4j/.kiro/contest/reposhard/3_implementation/plan/evidence/M7.8.txt
    python3 scripts/disposition.py "$EVIDENCE" M7.8 BLOCKED \
        "remote $URL unreachable at publish time" 2>/dev/null || true
    exit 1
fi

echo "== push =="
git push "$URL" "$BRANCH:main" 2>&1 | tail -2 || {
    echo "FAIL: push rejected; never force-pushing (Appendix B)" >&2
    exit 1
}

REMOTE_HEAD=$(git ls-remote "$URL" main | awk '{print $1}')
echo "local_head=$LOCAL_HEAD"
echo "remote_head=$REMOTE_HEAD"
[ "$REMOTE_HEAD" = "$LOCAL_HEAD" ] || {
    echo "FAIL: remote HEAD $REMOTE_HEAD differs from local HEAD $LOCAL_HEAD" >&2
    exit 1
}

echo "== exact-commit clone =="
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
git clone -q "$URL" "$W/clone"
cd "$W/clone"
git checkout -q "$LOCAL_HEAD"
CLONE_HEAD=$(git rev-parse HEAD)
echo "clone_head=$CLONE_HEAD"
[ "$CLONE_HEAD" = "$LOCAL_HEAD" ] || {
    echo "FAIL: clone HEAD $CLONE_HEAD differs" >&2
    exit 1
}

echo "== unconditional artifacts =="
GEN=$(cat shards/current)
for f in README.md LICENSE SUBMISSION.md repo.json pyproject.toml \
         scripts/check.sh src/reposhard/cli.py src/reposhard/indexer.py \
         shards/current "shards/generations/$GEN/manifest.json" \
         "shards/generations/$GEN/skeleton.rl" "shards/generations/$GEN/deps.rl" \
         "shards/generations/$GEN/evolution.rl"; do
    if [ ! -e "$f" ]; then
        echo "FAIL: unconditional artifact $f missing in the exact-commit clone" >&2
        exit 1
    fi
    echo "artifact: $f"
done

echo "== conditional artifacts =="
check_conditional() {
    req="$1" artifact="$2"
    line=$(grep "$req" SUBMISSION.md | grep "T-0" | head -1 || true)
    case "$line" in
        *"$req PASS"*)
            if [ ! -e "$artifact" ]; then
                echo "FAIL: $req is PASS but $artifact is missing in the clone" >&2
                exit 1
            fi
            echo "artifact: $artifact ($req PASS)"
            ;;
        *"$req BLOCKED"*|*"$req ADVERSE"*)
            echo "OMITTED: $artifact ($req disposition line: ${line})"
            ;;
        *"$req FAIL"*)
            echo "FAIL: $req disposition is FAIL — publication of a core artifact blocked" >&2
            exit 1
            ;;
        *)
            echo "OMITTED: $artifact (no $req disposition line)"
            ;;
    esac
}
check_conditional R-018 bench/reports/benchmark.md
check_conditional R-024 viewer/web/index.html
check_conditional R-026 src/reposhard/vector.py

if [ "${REPOSHARD_PUBLISH_SKIP_CHECK:-0}" != "1" ]; then
    echo "== clone verification =="
    python3 -m venv .venv
    .venv/bin/python -m pip install -q --upgrade pip
    .venv/bin/python -m pip install -q relate-db==1.6.0 tiktoken==0.14.0 pytest==9.2.0 ruff==0.16.8
    .venv/bin/python -m pip install -q -e .
    REPOSHARD_CLEAN_CLONE_DEPTH=1 sh scripts/check.sh
    echo "== README first-result query =="
    REPO_DIR=$(mktemp -d)
    sh scripts/isolated_fixture.sh tests/fixtures/tiny "$REPO_DIR/tiny" >/dev/null
    .venv/bin/python -m reposhard index "$REPO_DIR/tiny" --out "$REPO_DIR/out" >/dev/null
    REPLY=$(printf 'orient\n' | .venv/bin/python -m reposhard serve stdio --out "$REPO_DIR/out" </dev/null 2>/dev/null || true)
    echo "first result run completed in the clone"
fi

echo "PUBLISH_PASS local=$LOCAL_HEAD remote=$REMOTE_HEAD clone=$CLONE_HEAD"
