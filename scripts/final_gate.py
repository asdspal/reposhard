"""M5.9 final gate: damaged clones are rejected, then the intact clone passes.

Builds three temporary clones of the committed repository:
  1. one with shards/current removed — must return no_current_generation
  2. one with one byte flipped in a committed shard — must return shard_tampered
  3. the intact clone — creates its own .venv, installs the pins and the
     project, runs scripts/check.sh with REPOSHARD_CLEAN_CLONE_DEPTH=1
The build repository's own shards are never edited. Exits 1 on any other
result (OD-010 item 7).
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENV_PY = os.path.join(ROOT, ".venv", "bin", "python")


def sh(cmd, cwd=None, env=None, timeout=1200):
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True,
                          shell=isinstance(cmd, str), timeout=timeout, check=False)
    return proc


def clone_into(base, name):
    dest = os.path.join(base, name)
    proc = sh(["git", "clone", "-q", ROOT, dest])
    if proc.returncode != 0:
        print("FAIL: git clone:", proc.stderr[-500:])
        sys.exit(1)
    return dest


def orient_code(out_dir):
    """One orient call through the installed build venv against out_dir."""
    proc = sh([
        VENV_PY, "-c",
        "import json, sys; sys.path.insert(0, %r);"
        "from reposhard.tools.orient import reposhard_orient;"
        "print(json.dumps(reposhard_orient(sys.argv[1], 'morsel', 5)))" % os.path.join(ROOT, "src"),
        out_dir,
    ])
    if proc.returncode != 0:
        return "runner_error: " + proc.stderr[-300:]
    try:
        return json.loads(proc.stdout).get("error", {}).get("code") or json.loads(proc.stdout).get("code") or proc.stdout[:200]
    except ValueError:
        return "unparsable: " + proc.stdout[:200]


def main():
    work = tempfile.mkdtemp(prefix="final-gate-")
    print("workdir:", work)

    # 1. pointer-removed clone -> no_current_generation
    broken = clone_into(work, "no-pointer")
    os.unlink(os.path.join(broken, "shards", "current"))
    code = orient_code(os.path.join(broken, "shards"))
    print("pointer-removed clone:", code)
    if code != "no_current_generation":
        print("FAIL: expected no_current_generation, got", code)
        sys.exit(1)

    # 2. flipped-byte clone -> shard_tampered
    tampered = clone_into(work, "tampered")
    shard = os.path.join(tampered, "shards", "generations")
    gen = os.listdir(shard)[0]
    target = os.path.join(shard, gen, "evolution.rl")
    with open(target, "r+b") as fh:
        fh.seek(100)
        byte = fh.read(1)
        fh.seek(100)
        fh.write(bytes([byte[0] ^ 0x01]))
    code = orient_code(os.path.join(tampered, "shards"))
    print("flipped-byte clone:", code)
    if code != "shard_tampered":
        print("FAIL: expected shard_tampered, got", code)
        sys.exit(1)

    # 3. intact clone: own venv, pins, editable install, check.sh
    intact = clone_into(work, "intact")
    env = dict(os.environ)
    env["REPOSHARD_CLEAN_CLONE_DEPTH"] = "1"
    steps = [
        "python3 -m venv .venv",
        ".venv/bin/python -m pip install -q relate-db==1.6.0 tiktoken==0.14.0 pytest==9.2.0 ruff==0.16.8",
        ".venv/bin/python -m pip install -q -e .",
    ]
    for cmd in steps:
        print("+", cmd)
        proc = sh(cmd, cwd=intact, env=env, timeout=1200)
        if proc.returncode != 0:
            print("FAIL:", cmd, proc.stderr[-800:])
            sys.exit(1)
    print("+ sh scripts/check.sh")
    proc = sh("sh scripts/check.sh", cwd=intact, env=env, timeout=1200)
    print(proc.stdout[-1500:])
    if proc.returncode != 0:
        print("FAIL: check.sh in the intact clone")
        print(proc.stderr[-800:])
        sys.exit(1)
    print("INTACT_PASS")
    print("FINAL_GATE_PASS")


if __name__ == "__main__":
    main()
