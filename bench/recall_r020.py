#!/usr/bin/env python3
"""S-5a: parser recall for the change-task truth triples (blueprint 17.4, OD-003 item 9).

Compares the author truth triples of bench/labels/change_tasks.csv against an
independent AST scan that reads the source only and never imports RepoShard code.
The scan follows the resolution rules of blueprint 7.0a; recall is the share of
truth triples the scan recovers, reported separately for caller and test triples.
"""
import argparse
import ast
import csv
import sys
from pathlib import Path


def test_file(rel):
    base = rel.split("/")[-1]
    return (base.startswith("test_") and base.endswith(".py")) or base.endswith("_test.py")


def module_path(rel):
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def parse_repo(repo):
    modules = {}
    for path in sorted(Path(repo).rglob("*.py")):
        rel = path.relative_to(repo).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        modules[module_path(rel)] = (rel, tree)
    return modules


def top_level_defs(tree):
    defs = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            defs[node.name] = node
            if isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if isinstance(sub, ast.FunctionDef):
                        defs[node.name + "." + sub.name] = sub
    return defs


def import_bindings(tree, this_module):
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                out[a.asname or a.name.split(".")[0]] = ("module", a.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level:
                base = this_module.split(".")[:-node.level]
                mod = ".".join(base + ([mod] if mod else []))
            for a in node.names:
                out[a.asname or a.name] = ("from", mod, a.name)
    return out


def resolve(func, bindings, local_defs, cls, assigned):
    """Resolve a call per 7.0a to (module, qualname), or None. Independent implementation."""
    if isinstance(func, ast.Name):
        if func.id in local_defs:
            return (None, func.id)  # same module
        binding = bindings.get(func.id)
        if binding and binding[0] == "from":
            return (binding[1], binding[2])
        return None
    if isinstance(func, ast.Attribute):
        value = func.value
        if isinstance(value, ast.Name):
            if value.id in ("self", "cls") and cls:
                return (None, cls + "." + func.attr)
            if value.id in assigned:
                return (None, assigned[value.id] + "." + func.attr)
            binding = bindings.get(value.id)
            if binding:
                if binding[0] == "module":
                    return (binding[1], func.attr)
                return (binding[1] + "." + binding[2], func.attr)
    return None


def scan(repo):
    """Return {(symbol_qualkey): set of (relation, file, decl_line)} the scan recovers."""
    modules = parse_repo(repo)
    defs_by_module = {m: top_level_defs(t) for m, (r, t) in modules.items()}
    recovered = {}

    def record(target_mod, target_qual, relation, rel, decl_line):
        if target_mod is None:
            target_mod = this_module
        if target_mod not in modules:
            return
        tdefs = defs_by_module.get(target_mod, {})
        if target_qual not in tdefs:
            # constructor chains: qualname may be Class.method or the class itself
            return
        key = (modules[target_mod][0], target_qual)
        recovered.setdefault(key, set()).add((relation, rel, decl_line))

    for this_module, (rel, tree) in sorted(modules.items()):
        bindings = import_bindings(tree, this_module)
        local = top_level_defs(tree)
        is_test = test_file(rel)
        for node in tree.body:
            scopes = []
            if is_test and isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                scopes = [(node, None, "test")]
            elif not is_test:
                if isinstance(node, ast.FunctionDef):
                    scopes = [(node, None, "caller")]
                elif isinstance(node, ast.ClassDef):
                    scopes = [(s, node.name, "caller") for s in node.body if isinstance(s, ast.FunctionDef)]
            for fnode, cls, relation in scopes:
                assigned = {}
                for sub in ast.walk(fnode):
                    if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and \
                            isinstance(sub.targets[0], ast.Name) and isinstance(sub.value, ast.Call):
                        callee = sub.value.func
                        cname = callee.id if isinstance(callee, ast.Name) else \
                            (callee.attr if isinstance(callee, ast.Attribute) else None)
                        if cname:
                            assigned[sub.targets[0].id] = cname
                for sub in ast.walk(fnode):
                    if isinstance(sub, ast.Call):
                        hit = resolve(sub.func, bindings, local, cls, assigned)
                        if hit:
                            record(hit[0], hit[1], relation, rel, fnode.lineno)
    return recovered


def load_labels(path):
    rows = {}
    with open(path) as fh:
        for row in csv.DictReader(fh):
            rows.setdefault(row["symbol_id"], []).append(
                (row["relation"], row["file"], int(row["line"])))
    return rows


def main():
    parser = argparse.ArgumentParser(description="S-5a parser recall for the R-020 truth triples")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--labels", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    labels = load_labels(args.labels)
    recovered = scan(args.repo)
    lines = ["S-5a parser recall for the change-task truth triples (R-020)",
             "scan: independent AST pass of bench/recall_r020.py; the tool is never imported",
             ""]
    totals = {"caller": [0, 0], "test": [0, 0]}
    for sid in sorted(labels):
        # symbol key: file + qualname extracted from the symbol id
        parts = sid.split(":")
        rel = parts[1]
        qualname = parts[2]
        key = (rel, qualname)
        found = recovered.get(key, set())
        lines.append(f"task {sid}")
        for relation, file_, line in sorted(labels[sid]):
            ok = (relation, file_, line) in found
            totals.setdefault(relation, [0, 0])
            totals[relation][0] += 1 if ok else 0
            totals[relation][1] += 1
            lines.append(f"  {'recovered' if ok else 'MISSED   '} {relation} {file_}:{line}")
    lines.append("")
    for relation in ("caller", "test"):
        got, total = totals.get(relation, [0, 0])
        ratio = (got / total) if total else 0.0
        lines.append(f"{relation} recall: {got}/{total} = {ratio:.3f}")
    text = "\n".join(lines) + "\n"
    Path(args.out).write_text(text, encoding="utf-8")
    # the canonical report path gets the same content when --out differs
    canonical = Path(__file__).resolve().parent / "reports" / "recall_R020_results.txt"
    if Path(args.out).resolve() != canonical.resolve():
        canonical.write_text(text, encoding="utf-8")
    print(f"caller {totals.get('caller')} test {totals.get('test')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
