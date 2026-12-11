#!/usr/bin/env python3
"""Arm B: orient plus blast-radius calls on the issue text (M6.3).

Input: the issue text file and the shared query from bench/extract_terms.py only.
  1. one reposhard_orient call with the shared query and k 20
  2. the selected symbols are the PublicAPI rows matching the shared term set,
     in response order (the module-level filter of blueprint 17.2 carried to the
     issue-text term set of OD-009 item 2)
  3. one reposhard_blast_radius call per selected symbol at depth 1, up to 20
  4. the import and test rows of all responses are the arm output
Budgets: the same four limits as Arm A (42 invocations, 65536 bytes, 8192 tokens,
60 seconds). A shared term absent from the orient response is invalid_selection.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from budgets import Budget

from reposhard.tools.blast import reposhard_blast_radius
from reposhard.tools.orient import reposhard_orient


def term_names(terms):
    return sorted({s for info in terms["modules"].values() for s in info["symbols"]})


def name_matches(row_name, names):
    final = row_name.split(".")[-1]
    return row_name in names or final in names


def run_arm_b(issue_path, terms_path, shards, overrides=None):
    Path(issue_path).read_text(encoding="utf-8")  # input contract: the issue text exists
    terms = json.loads(Path(terms_path).read_text(encoding="utf-8"))
    names = term_names(terms)
    budget = Budget(overrides)
    rows_out = []
    selected = []
    invalid = []
    orient = reposhard_orient(shards, terms["query"], 20)
    if not budget.spend(json.dumps(orient, sort_keys=True)):
        pass
    api_rows = [r for r in orient.get("rows", []) if r.get("row_kind") == "PublicAPI"]
    selected = [r for r in api_rows if name_matches(r["name"], names)]
    covered = set()
    for row in selected:
        covered.add(row["name"])
        covered.add(row["name"].split(".")[-1])
    invalid = [n for n in names if n not in covered]
    for row in selected[:20]:
        result = reposhard_blast_radius(shards, row["row_id"], 1)
        if not budget.spend(json.dumps(result, sort_keys=True)):
            break
        for brow in result.get("rows", []):
            if brow.get("relation") in ("import", "test"):
                rows_out.append(brow)
    report = {
        "selected": sorted(r["name"] for r in selected),
        "orient_files": sorted({r["path"] for r in api_rows if isinstance(r.get("path"), str)}),
        "invalid_selection": invalid,
        "rows": rows_out,
    }
    report.update(budget.report())
    return report


def main():
    parser = argparse.ArgumentParser(description="Arm B: orient plus blast radius")
    parser.add_argument("--issue", required=True)
    parser.add_argument("--terms", required=True)
    parser.add_argument("--shards", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--budget-override", default=None,
                        help="test seam only: JSON dict overriding budget enforcement")
    args = parser.parse_args()
    overrides = json.loads(args.budget_override) if args.budget_override else None
    report = run_arm_b(args.issue, args.terms, args.shards, overrides)
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"selected: {len(report['selected'])} invalid: {len(report['invalid_selection'])} "
          f"invocations: {report['invocations']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
