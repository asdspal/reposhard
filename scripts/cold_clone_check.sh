#!/bin/sh
# M5.6/R-015: cold clone run that follows the README only.
#
# Usage:
#   sh scripts/cold_clone_check.sh --url <clone-url>
#   sh scripts/cold_clone_check.sh --from-repo-json repo.json
#
# Clones into a temp directory, creates a fresh .venv inside the clone (never
# reuses the build repository's venv), installs the project with
# `.venv/bin/python -m pip install -e .`, runs the import/module-help smoke
# test, then executes the README first-result commands as written. Exits 1
# on any failure, including a clone HEAD that differs from the local HEAD.
set -eu

URL=""
if [ "${1:-}" = "--url" ]; then
    URL="$2"
elif [ "${1:-}" = "--from-repo-json" ]; then
    URL=$(python3 -c "import json; print(json.load(open('$2'))['public_clone_url'])")
else
    echo "usage: sh scripts/cold_clone_check.sh --url <url> | --from-repo-json repo.json" >&2
    exit 2
fi

LOCAL_HEAD=$(git rev-parse HEAD)
REMOTE_HEAD=$(git ls-remote "$URL" HEAD 2>/dev/null | awk '{print $1}') || REMOTE_HEAD=""
# ls-remote HEAD for file:// urls works too; for the public url it proves
# local and remote agree before cloning.
if [ -n "$REMOTE_HEAD" ] && [ "$REMOTE_HEAD" != "$LOCAL_HEAD" ]; then
    echo "FAIL: remote HEAD $REMOTE_HEAD differs from local HEAD $LOCAL_HEAD" >&2
    exit 1
fi

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
echo "cloning $URL"
git clone -q "$URL" "$WORK/clone"
cd "$WORK/clone"
CLONE_HEAD=$(git rev-parse HEAD)
echo "local HEAD:  $LOCAL_HEAD"
echo "clone HEAD:  $CLONE_HEAD"
if [ "$CLONE_HEAD" != "$LOCAL_HEAD" ]; then
    echo "FAIL: clone HEAD differs from local HEAD" >&2
    exit 1
fi

# --- the README first-result block, read from README.md only -------------
python3 - "$PWD" <<'PYEOF'
import re
import subprocess
import sys

root = sys.argv[1]
text = open("README.md").read()
m = re.search(r"^#+.*first result.*?\n(.*?)^```\w*\n(.*?)^```", text,
              re.MULTILINE | re.DOTALL | re.IGNORECASE)
if not m:
    print("FAIL: no fenced block under a first-result heading in README.md")
    sys.exit(1)
lines = [ln for ln in m.group(2).splitlines() if ln.strip() and not ln.startswith("#")]
print("README first-result commands:")
for ln in lines:
    print("  " + ln)

def run(cmd, **kw):
    print("+ " + cmd)
    proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True, **kw)
    if proc.stdout:
        print(proc.stdout[:2000])
    if proc.returncode != 0:
        print("FAIL (%d): %s" % (proc.returncode, cmd))
        print(proc.stderr[-1500:])
        sys.exit(1)
    return proc

executed = []
for ln in lines:
    if "serve stdio" in ln:
        # the server runs until the host closes stdin; a first query result is
        # one initialize + one reposhard_orient call over the MCP stdio framing
        payload = (
            '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"cold-clone","version":"0"}}}\n'
            '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
            '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"reposhard_orient","arguments":{"query":"morsel","k":5}}}\n'
        )
        print("+ " + ln + "   (driven with one initialize and one reposhard_orient call)")
        proc = subprocess.run(ln, shell=True, cwd=root, input=payload,
                              capture_output=True, text=True)
        out = proc.stdout
        answer = [l for l in out.splitlines() if '"id":2' in l or '"id": 2' in l]
        if not answer:
            print("FAIL: no tools/call response on stdout")
            print(out[-1500:])
            print(proc.stderr[-1500:])
            sys.exit(1)
        print("first query result:")
        print(answer[0][:1200])
    elif "/path/to/repo" in ln:
        print("+ " + ln + "   (alternative branch of the README, not executed in the cold clone)")
    else:
        run(ln)
    executed.append(ln)

print("SMOKE: import and module-help")
run(".venv/bin/python -c \"import reposhard; print('import ok')\"")
run(".venv/bin/python -m reposhard --help")
print("COLD_CLONE_PASS")
PYEOF
