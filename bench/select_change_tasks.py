#!/usr/bin/env python3
"""Select labelled change tasks for R-020 (blueprint 17.3, OD-003 item 2).

Scans the pinned repository with its own AST pass — RepoShard is never called —
using the resolution rules of blueprint 7.0a:
  - bare f() resolves to a same-module or import-bound f
  - self.m() inside class K resolves to method K.m
  - obj.m() with obj = K() assigned in the same function resolves to K.m
  - mod.attr() resolves through import bindings (from/import forms, aliases)
A symbol qualifies when it has at least one direct caller (a call inside a
production symbol) and at least one direct test (a call inside a top-level
test_ function of a test file). Depth-2 or depth-3 relations are not used.
Qualifying symbols are sorted by symbol_id; the first 30 would be taken.
When fewer than 30 qualify, ADVERSE is recorded through scripts/disposition.py
with the population size and the sample is not shrunk; exit 0.
"""
import argparse
import ast
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path


def is_test_file(rel):
    """Blueprint 7.0a: test files are named test_*.py or *_test.py (basename only)."""
    base = rel.split("/")[-1]
    return (base.startswith("test_") and base.endswith(".py")) or base.endswith("_test.py")


def python_files(repo):
    out = []
    for base, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "__pycache__"))
        for name in sorted(files):
            if name.endswith(".py"):
                out.append(os.path.relpath(os.path.join(base, name), repo).replace(os.sep, "/"))
    return sorted(out)


def argtext_of(node):
    """Argument text exactly as the signature hash input of blueprint 7.0a."""
    args = node.args
    parts = []
    pos = list(args.posonlyargs) + list(args.args) if hasattr(args, "posonlyargs") else list(args.args)
    for a in pos:
        parts.append(a.arg + (":" + ast.unparse(a.annotation) if a.annotation else ""))
    if args.vararg:
        parts.append("*" + args.vararg.arg)
    for a in args.kwonlyargs:
        parts.append(a.arg + (":" + ast.unparse(a.annotation) if a.annotation else ""))
    if args.kwarg:
        parts.append("**" + args.kwarg.arg)
    return ",".join(parts)


def sig_hash(qualname, argtext):
    return hashlib.sha256((qualname + "(" + argtext + ")").encode("utf-8")).hexdigest()[:8]


def module_of(rel):
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def scan_repo(repo):
    """Independent AST pass: symbols, calls, test calls, import bindings per file."""
    files = {}
    for rel in python_files(repo):
        try:
            tree = ast.parse((Path(repo) / rel).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        symbols = {}  # qualname -> {"kind", "line", "node"}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                symbols[node.name] = {"kind": "function", "node": node}
            elif isinstance(node, ast.ClassDef):
                symbols[node.name] = {"kind": "class", "node": node}
                for sub in node.body:
                    if isinstance(sub, ast.FunctionDef):
                        symbols[node.name + "." + sub.name] = {"kind": "method", "node": sub,
                                                               "class": node.name}
        # import bindings: name -> (module, attr-or-None)
        bindings = {}
        pkg = module_of(rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    bindings[alias.asname or alias.name.split(".")[0]] = (alias.name, None)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level:
                    base = pkg.split(".")[:len(pkg.split(".")) - node.level]
                    mod = ".".join(base + ([mod] if mod else []))
                for alias in node.names:
                    bindings[alias.asname or alias.name] = (mod, alias.name)
        files[rel] = {"tree": tree, "symbols": symbols, "bindings": bindings}
    return files


def resolve_call(func, bindings, file_symbols, enclosing_class, assigned, files_by_module, this_module):
    """Resolve a call func to (module, qualname) per 7.0a, or None."""
    if isinstance(func, ast.Name):
        name = func.id
        if name in file_symbols:
            return (this_module, name)
        if name in bindings:
            mod, attr = bindings[name]
            return (mod, attr) if attr else None
        return None
    if isinstance(func, ast.Attribute):
        value = func.value
        if isinstance(value, ast.Name):
            if value.id == "self" and enclosing_class:
                return (this_module, enclosing_class + "." + func.attr)
            if value.id in assigned:
                return (this_module, assigned[value.id] + "." + func.attr)
            if value.id in bindings:
                mod, attr = bindings[value.id]
                if attr:
                    # from x import y; y.z() — y may be a module or attribute; treat as module path
                    return (mod + "." + attr, func.attr)
                return (mod, func.attr)
        # chained: pkg.b.f()
        parts = []
        node = func
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            parts.append(node.id)
            parts.reverse()
            if parts[0] in bindings:
                mod, _attr = bindings[parts[0]]
                chain = mod.split(".") + parts[1:]
                return (".".join(chain[:-1]), chain[-1])
    return None


def scan(repo):
    """Return the qualifying symbol_ids and the scan detail."""
    files = scan_repo(repo)
    # index modules to files for cross-file resolution
    module_file = {}
    for rel in files:
        module_file[module_of(rel)] = rel

    def symbol_in_module(mod, qualname):
        rel = module_file.get(mod)
        if rel is None:
            return None
        syms = files[rel]["symbols"]
        if qualname in syms:
            return (rel, qualname)
        return None

    callers = {}  # (rel, qualname) -> set of caller keys
    tests = {}
    for rel, info in files.items():
        this_module = module_of(rel)
        test_file = is_test_file(rel)

        def visit(node, enclosing_class, in_test, in_production, scope,
                  info=info, this_module=this_module):
            assigned = {}
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and \
                        isinstance(sub.targets[0], ast.Name) and isinstance(sub.value, ast.Call):
                    callee = sub.value.func
                    cname = None
                    if isinstance(callee, ast.Name):
                        cname = callee.id
                    elif isinstance(callee, ast.Attribute):
                        cname = callee.attr
                    if cname:
                        assigned[sub.targets[0].id] = cname
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    target = resolve_call(sub.func, info["bindings"], info["symbols"],
                                          enclosing_class, assigned, module_file, this_module)
                    if target is None:
                        continue
                    mod, qualname = target
                    hit = symbol_in_module(mod, qualname)
                    if hit:
                        if in_test:
                            tests.setdefault(hit, set()).add(scope)
                        elif in_production:
                            callers.setdefault(hit, set()).add(scope)
        for node in info["tree"].body:
            if isinstance(node, ast.FunctionDef):
                if test_file and node.name.startswith("test_"):
                    visit(node, None, True, False, node.name)
                elif not test_file:
                    visit(node, None, False, True, node.name)
            elif isinstance(node, ast.ClassDef) and not test_file:
                for sub in node.body:
                    if isinstance(sub, ast.FunctionDef):
                        visit(sub, node.name, False, True, node.name + "." + sub.name)

    qualifying = []
    for (rel, qualname), cr in sorted(callers.items()):
        if (rel, qualname) in tests and not is_test_file(rel):
            info = files[rel]["symbols"][qualname]
            kind = info["kind"]
            argtext = argtext_of(info["node"]) if kind in ("function", "method") else ""
            sid = f"py:{rel}:{qualname}:{kind}:{sig_hash(qualname, argtext)}"
            qualifying.append(sid)
    qualifying.sort()
    return {"qualifying": qualifying, "population": len(qualifying)}


def main():
    parser = argparse.ArgumentParser(description="select R-020 change tasks by independent AST scan")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--scan-fixture", default=None,
                        help="test seam: read scan results from this JSON instead of scanning")
    args = parser.parse_args()
    if args.scan_fixture:
        scan_result = json.loads(Path(args.scan_fixture).read_text())
        scan_result.setdefault("population", len(scan_result["qualifying"]))
    else:
        scan_result = scan(args.repo)
    population = scan_result["population"]
    qualifying = sorted(scan_result["qualifying"])
    adverse = population < 30
    selected = [] if adverse else qualifying[:30]
    out = {
        "population": population,
        "qualifying": qualifying,
        "selected": selected,
        "disposition": "ADVERSE" if adverse else "PASS",
        "sample_shrunk": False,
    }
    Path(args.out).write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if adverse:
        root = Path(__file__).resolve().parent.parent
        subprocess.run(
            [sys.executable, str(root / "scripts" / "disposition.py"), args.evidence,
             "M6.5", "ADVERSE",
             (f"T-020 population count {population} below 30; the sample is not shrunk "
              "and the pytest scoring step is skipped")],
            check=False)
    print(f"population: {population} disposition: {'ADVERSE' if adverse else 'PASS'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
