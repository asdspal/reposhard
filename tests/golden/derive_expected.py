"""M5.2: independent derivation of the golden rows for the committed shards.

Every expectation is derived from the pinned source tree and its git history
by the contract rules of blueprint 7.0a/7.1/7.2, never from reposhard output.
Run: python tests/golden/derive_expected.py /tmp/requests-76dfda3
Writes tests/golden/expected.json.
"""
import ast
import hashlib
import json
import os
import re
import subprocess
import sys

REPO = sys.argv[1] if len(sys.argv) > 1 else "/tmp/requests-76dfda3"
OUT = os.path.join(os.path.dirname(__file__), "expected.json")


def is_test_file(path):
    base = os.path.basename(path)
    return (base.startswith("test_") and base.endswith(".py")) or base.endswith("_test.py")


def sig_hash(qualname, argtext):
    return hashlib.sha256((qualname + "(" + argtext + ")").encode()).hexdigest()[:8]


# ---------- blast seed: py:src/requests/help.py:info ----------
# Hand-read positions (verified by eye against the source, see evidence):
# - def main(): line 126 column 0; the info() call site line 128 column 21.
# - seed id hash: sha256 of "info" + "()"; main id hash: sha256 of "main" + "()".
# Only same-module resolution applies: nothing else in production calls info,
# no production file imports help.py, and tests/test_help.py imports it by the
# absolute path requests.help which does not resolve to a repository module
# path (src layout), so there are no import rows and no test rows.
blast_rows = [
    {
        "relation": "caller",
        "file": "src/requests/help.py",
        "line": 126,
        "column": 0,
        "call_line": 128,
        "call_column": 21,
        "signature": "def main()",
        "depth": 1,
        "node_id": "py:src/requests/help.py:main:function:" + sig_hash("main", ""),
    }
]
seed_id = "py:src/requests/help.py:info:function:" + sig_hash("info", "")

# ---------- orient seed query: "morsel" ----------
# Independent reimplementation of 7.1 scoring over the pinned source.
TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text):
    return set(TOKEN.findall(text.lower()))


py_files = []
for root, _dirs, files in os.walk(REPO):
    if ".git" in root.split(os.sep):
        continue
    for f in sorted(files):
        if f.endswith(".py"):
            rel = os.path.relpath(os.path.join(root, f), REPO)
            if not is_test_file(rel):
                py_files.append(rel)


def argtext_of(node):
    parts = []
    a = node.args
    pos = list(a.posonlyargs) + list(a.args)
    defaults = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    for arg, default in zip(pos, defaults):
        text = arg.arg
        if arg.annotation is not None:
            text += ": " + ast.unparse(arg.annotation)
        if default is not None:
            text += "=" + ast.unparse(default)
        parts.append(text)
    if a.vararg:
        parts.append("*" + a.vararg.arg)
    elif a.kwonlyargs:
        parts.append("*")
    for arg, default in zip(a.kwonlyargs, a.kw_defaults):
        text = arg.arg
        if arg.annotation is not None:
            text += ": " + ast.unparse(arg.annotation)
        if default is not None:
            text += "=" + ast.unparse(default)
        parts.append(text)
    if a.kwarg:
        parts.append("**" + a.kwarg.arg)
    return ", ".join(parts)


rows_orient = []
QUERY = "morsel"
qtokens = tokens(QUERY)
for rel in py_files:
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        src = fh.read()
    tree = ast.parse(src)
    # Module row: path weight 5, summary weight 1
    doc = ast.get_docstring(tree) or ""
    first = doc.splitlines()[0] if doc.splitlines() else ""
    names = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not node.name.startswith("_"):
            names.append(node.name)
    summary = (first + " " + " ".join(names))[:160].strip() if (first or names) else ""
    score = 0
    ptok = tokens(rel)
    stok = tokens(summary)
    for t in qtokens:
        if t in ptok:
            score += 5
        if t in stok:
            score += 1
    if score:
        rows_orient.append({"row_kind": "Module", "path": rel, "name": os.path.basename(rel), "score": score})
    # PublicAPI rows
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not node.name.startswith("_"):
            members = [(node.name, node, "class" if isinstance(node, ast.ClassDef) else "function")]
            if isinstance(node, ast.ClassDef):
                for m in node.body:
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and not m.name.startswith("_"):
                        members.append((node.name + "." + m.name, m, "method"))
            for qual, sub, kind in members:
                argtext = "" if kind == "class" else argtext_of(sub)
                sig = qual if kind == "class" else qual + "(" + argtext + ")"
                score = 0
                ntok = tokens(qual)
                stok = tokens(sig) | tokens(rel)
                for t in qtokens:
                    if t in ntok:
                        score += 10
                    if t in stok:
                        score += 2
                if score:
                    rows_orient.append({
                        "row_kind": "PublicAPI", "path": rel, "name": qual,
                        "api_kind": kind, "score": score,
                    })

# total matches and top-5 ordering; path asc, row_kind asc, api_kind asc, row_id asc
def sortkey(r):
    return (-r["score"], r["path"], r["row_kind"], r.get("api_kind") or "", r["name"])

rows_orient.sort(key=sortkey)
orient_total = len(rows_orient)
orient_top = rows_orient[:5]

# ---------- hidden coupling seed file: src/requests/models.py ----------
# Independent recount from git history by the 7.2 rules: non-merge commits
# touching at most 50 files; renames followed so every historical path maps
# to its HEAD path. Parsed from git log --name-status -M, newest first:
# after counting a commit, crossing a rename R old new means that before the
# commit the file lived at `old`, so `old` inherits the HEAD name of `new`.
log = subprocess.run(
    ["git", "-C", REPO, "log", "--no-merges", "--format=COMMIT%x00", "--name-status", "-M", "HEAD"],
    capture_output=True, text=True, check=True,
).stdout


def commit_iter(text):
    files = set()
    renames = []
    count = 0
    started = False
    for line in text.splitlines():
        if line.startswith("COMMIT\x00"):
            if started:
                yield count, files, renames
            files = set()
            renames = []
            count = 0
            started = True
            continue
        if not line.strip():
            continue
        parts = line.split("\t")
        status = parts[0]
        count += 1
        if status.startswith("R"):
            renames.append((parts[1], parts[2]))
            files.add(parts[2])
        elif status[0] in "ACDMT":
            files.add(parts[-1])
    if started:
        yield count, files, renames


head_of = {}
mapped_commits = []
for count, files, renames in commit_iter(log):
    mapped = {head_of.get(f, f) for f in files}
    mapped_commits.append((count, mapped))
    for old, new in renames:
        head_of[old] = head_of.get(new, new)
        head_of.pop(new, None)

SEED = "src/requests/models.py"
churn = {}
paircount = {}
included = 0
for count, files in mapped_commits:
    # the 50-file rule counts the normalized set, matching the blueprint's
    # MEASURED drop count of 2: mass-rename commits can converge several raw
    # entries onto one HEAD path (e.g. the chardet/charade vendoring swap in
    # 1960daba, where both lineages end at the same final path).
    if len(files) > 50:
        continue
    included += 1
    for f in files:
        churn[f] = churn.get(f, 0) + 1
    if SEED in files:
        for other in files:
            if other != SEED:
                key = tuple(sorted([SEED, other]))
                paircount[key] = paircount.get(key, 0) + 1

pairs = []
for (a, b), count in paircount.items():
    if count >= 3:
        weight = count / min(churn[a], churn[b])
        other = b if a == SEED else a
        pairs.append({
            "path": other,
            "count": count,
            "weight": weight,
            "churn_score": churn[other],
        })
# the golden call passes no min_weight, so the 9.2 default of 0.3 applies
pairs = [p for p in pairs if p["weight"] >= 0.3]
pairs.sort(key=lambda r: (-r["weight"], r["path"]))
print("included commits:", included, "churn of seed:", churn.get(SEED))

expected = {
    "seed_symbol_id": seed_id,
    "blast": {str(d): blast_rows for d in (1, 2, 3)},
    "orient": {
        "query": QUERY,
        "k": 5,
        "total": orient_total,
        "rows": orient_top,
        "truncated": orient_total > 5,
    },
    "hidden": {
        "file": SEED,
        "rows": pairs,
    },
    "derivation": "independent ast walk of the pinned source plus git log recount; method in tests/golden/derive_expected.py; never from reposhard output",
}
with open(OUT, "w") as fh:
    json.dump(expected, fh, indent=2, sort_keys=True)
    fh.write("\n")
print("seed:", seed_id)
print("blast rows:", len(blast_rows))
print("orient total:", orient_total, "top:", [(r['name'], r['score']) for r in orient_top])
print("hidden pairs for", SEED, ":", len(pairs))
for p in pairs[:5]:
    print("  ", p["path"], p["count"], round(p["weight"], 4))
