#!/usr/bin/env python3
"""Arm A: scripted grep and read baseline on the issue text (M6.2).

Input: the issue text file and the shared term list from bench/extract_terms.py only.
Procedure (blueprint 17.2, adapted for issue-text tasks):
  1. one grep over the repository for import lines naming each matched module
     (final name component), sorted by path
  2. one whole-word grep under the test directories for each matched symbol name
  3. the candidate set is the union of the hit files, in path order
  4. one full read per candidate, in path order
  5. one deterministic AST confirmation pass over the read candidates, reporting
     importers of the module and test files with a call to a matched symbol inside
     a top-level test_ function
Every grep, read and AST confirmation run counts as one invocation. The arm stops
when the first of the four budgets is reached.
"""
import argparse
import ast
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from budgets import Budget

IMPORT_LINE_RE = re.compile(r"^\s*(import\s|from\s)")


def word_pattern(name):
    return re.compile(r"\b" + re.escape(name) + r"\b")


def python_files(repo):
    repo = Path(repo)
    return sorted(p.relative_to(repo).as_posix() for p in repo.rglob("*.py"))


def is_test_path(rel):
    parts = rel.split("/")
    return any(p.startswith("test") for p in parts[:-1]) or parts[-1].startswith("test_")


def grep_import_lines(repo, component):
    """One textual grep pass for import lines naming the module's final component."""
    pat = word_pattern(component)
    hits = {}
    for rel in python_files(repo):
        try:
            lines = (Path(repo) / rel).read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        matched = [ln for ln in lines if IMPORT_LINE_RE.match(ln) and pat.search(ln)]
        if matched:
            hits[rel] = matched
    return hits


def grep_tests_whole_word(repo, name):
    """One whole-word grep pass under the test files for the symbol name."""
    pat = word_pattern(name)
    hits = {}
    for rel in python_files(repo):
        if not is_test_path(rel):
            continue
        try:
            text = (Path(repo) / rel).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if pat.search(text):
            hits[rel] = [ln for ln in text.splitlines() if pat.search(ln)]
    return hits


def confirm_ast(repo, candidates, modules):
    """Deterministic AST confirmation over the read candidates.

    Returns (importers, test_files): importers are files with any import form naming
    a matched module (dotted or final component, including from-import of the submodule
    name); test files are files with a call to a matched symbol inside a top-level
    test_ function."""
    importers = []
    test_files = []
    symbol_names = set()
    components = {}
    for dotted, info in modules.items():
        components[dotted] = dotted.split(".")[-1]
        symbol_names.update(info["symbols"])
    for rel in candidates:
        try:
            tree = ast.parse((Path(repo) / rel).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        is_importer = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for dotted, comp in components.items():
                        if alias.name == dotted or alias.name.split(".")[-1] == comp:
                            is_importer = True
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for dotted, comp in components.items():
                    if mod == dotted or (mod and mod.split(".")[-1] == comp):
                        is_importer = True
                    for alias in node.names:
                        if alias.name == comp:
                            is_importer = True
        if is_importer:
            importers.append(rel)
        if is_test_path(rel):
            for node in tree.body:
                if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Call):
                            func = sub.func
                            callee = None
                            if isinstance(func, ast.Name):
                                callee = func.id
                            elif isinstance(func, ast.Attribute):
                                callee = func.attr
                            if callee in symbol_names and rel not in test_files:
                                test_files.append(rel)
    return sorted(importers), sorted(test_files)


def run_arm_a(issue_path, terms_path, repo):
    Path(issue_path).read_text(encoding="utf-8")  # input contract: the issue text exists
    terms = json.loads(Path(terms_path).read_text(encoding="utf-8"))
    budget = Budget()
    candidates = set()
    provenance = {"import_grep_hits": [], "test_grep_hits": []}
    # stage 1: one grep per matched module
    for dotted in sorted(terms["modules"]):
        comp = dotted.split(".")[-1]
        hits = grep_import_lines(repo, comp)
        output = "\n".join(ln for hit in hits.values() for ln in hit)
        if not budget.spend(output):
            break
        for rel in sorted(hits):
            candidates.add(rel)
            provenance["import_grep_hits"].append(rel)
    # stage 2: one whole-word grep per matched symbol name
    names = sorted({s for info in terms["modules"].values() for s in info["symbols"]})
    for name in names:
        hits = grep_tests_whole_word(repo, name)
        output = "\n".join(ln for hit in hits.values() for ln in hit)
        if not budget.spend(output):
            break
        for rel in sorted(hits):
            candidates.add(rel)
            if rel not in provenance["test_grep_hits"]:
                provenance["test_grep_hits"].append(rel)
    # stage 3/4: one full read per candidate, in path order
    read_candidates = []
    for rel in sorted(candidates):
        try:
            text = (Path(repo) / rel).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if not budget.spend(text):
            break
        read_candidates.append(rel)
    # stage 5: one AST confirmation pass
    importers, test_files = [], []
    if read_candidates and budget.spend():
        importers, test_files = confirm_ast(repo, read_candidates, terms["modules"])
    report = {
        "importers": importers,
        "test_files": test_files,
        "candidates": read_candidates,
        "provenance": provenance,
    }
    report.update(budget.report())
    return report


def main():
    parser = argparse.ArgumentParser(description="Arm A: scripted grep/read baseline")
    parser.add_argument("--issue", required=True)
    parser.add_argument("--terms", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    report = run_arm_a(args.issue, args.terms, args.repo)
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"importers: {len(report['importers'])} test_files: {len(report['test_files'])} "
          f"invocations: {report['invocations']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
