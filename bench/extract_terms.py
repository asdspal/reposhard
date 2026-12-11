#!/usr/bin/env python3
"""Deterministic term extractor shared by both benchmark arms (M6.2, OD-009 item 2).

Reads the issue text, scans the repository modules and symbols with its own AST pass,
and writes the matched module and symbol terms as JSON. The output and its SHA-256
are recorded before any arm runs.
"""
import argparse
import ast
import hashlib
import json
import re
import sys
from pathlib import Path

IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")


def scan_repo(repo):
    """Return {dotted_module: {"path": rel, "symbols": [names]}} for every .py module."""
    modules = {}
    repo = Path(repo)
    for path in sorted(repo.rglob("*.py")):
        rel = path.relative_to(repo).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        parts = list(path.relative_to(repo).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        dotted = ".".join(parts)
        symbols = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                symbols.append(node.name)
                if isinstance(node, ast.ClassDef):
                    for sub in node.body:
                        if isinstance(sub, ast.FunctionDef):
                            symbols.append(sub.name)
        modules[dotted] = {"path": rel, "symbols": symbols}
    return modules


def extract(issue_text, repo):
    """Match identifiers and dotted names of the issue text to repository modules/symbols."""
    modules = scan_repo(repo)
    words = set(IDENT_RE.findall(issue_text))
    idents = set()
    for word in words:
        idents.update(word.split("."))
    matched = {}
    for dotted, info in sorted(modules.items()):
        if dotted not in words and dotted.split(".")[-1] not in words:
            continue
        syms = sorted({s for s in info["symbols"] if s in idents})
        matched[dotted] = {"path": info["path"], "symbols": syms}
    query_terms = []
    for dotted in sorted(matched):
        query_terms.append(dotted)
        query_terms.extend(matched[dotted]["symbols"])
    return {"modules": matched, "query": " ".join(query_terms)}


def main():
    parser = argparse.ArgumentParser(description="extract benchmark terms from issue text")
    parser.add_argument("--issue", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    issue_text = Path(args.issue).read_text(encoding="utf-8")
    result = extract(issue_text, args.repo)
    payload = json.dumps(result, indent=2, sort_keys=True) + "\n"
    result["sha256"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    # the hash covers the module/symbol content only, not itself
    final = json.dumps(result, indent=2, sort_keys=True) + "\n"
    Path(args.out).write_text(final, encoding="utf-8")
    print(f"modules: {len(result['modules'])} sha256 {result['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
