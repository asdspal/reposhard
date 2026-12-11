#!/usr/bin/env python3
"""Score R-020 change tasks: precision and recall on exact (relation, file, line) triples.

Predicted set: blast depth 3, depth-1 caller rows and test rows only, deduplicated;
deeper caller rows and import rows are not scored. Matching is exact equality of
relation, file and line. Precision is undefined when TP + FP is zero; such tasks
are counted, never zeroed. Recall is always defined because every task has at
least one truth triple.
"""
import argparse
import json
import sys
from pathlib import Path


def normalize(triples):
    """Deduplicate (relation, file, line) triples."""
    return sorted({(t[0], t[1], int(t[2])) for t in triples})


def score(truth, predicted):
    per_task = []
    tot_tp = tot_fp = tot_fn = 0
    undefined = 0
    for task in sorted(truth):
        t_set = set(normalize(truth[task]))
        p_set = set(normalize(predicted.get(task, [])))
        tp = len(t_set & p_set)
        fp = len(p_set - t_set)
        fn = len(t_set - p_set)
        tot_tp += tp
        tot_fp += fp
        tot_fn += fn
        if tp + fp == 0:
            undefined += 1
        per_task.append({
            "task": task,
            "tp": tp, "fp": fp, "fn": fn,
            "precision": (tp / (tp + fp)) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else 0.0,
        })
    return {
        "per_task": per_task,
        "undefined_precision_count": undefined,
        "micro": {
            "tp": tot_tp, "fp": tot_fp, "fn": tot_fn,
            "precision": (tot_tp / (tot_tp + tot_fp)) if tot_tp + tot_fp else None,
            "recall": tot_tp / (tot_tp + tot_fn) if tot_tp + tot_fn else None,
        },
    }


def main():
    parser = argparse.ArgumentParser(description="score R-020 change-task predictions")
    parser.add_argument("--truth", required=True)
    parser.add_argument("--predicted", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    truth = json.loads(Path(args.truth).read_text())
    predicted = json.loads(Path(args.predicted).read_text())
    report = score(truth, predicted)
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"tasks: {len(report['per_task'])} micro precision: {report['micro']['precision']} "
          f"micro recall: {report['micro']['recall']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
