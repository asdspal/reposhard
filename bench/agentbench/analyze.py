"""Aggregate agent-eval result files into the comparison table."""
import json
import sys
from collections import defaultdict
from pathlib import Path


def load(result_dirs):
    cells = defaultdict(list)
    for d in result_dirs:
        for path in sorted(Path(d).glob("*--*.json")):
            rec = json.loads(path.read_text())
            cells[(rec["task_id"], rec["arm"])].append(rec)
    return cells


def aggregate(records):
    n = len(records)
    hits = sum(r["score"]["hit"] for r in records)
    recalls = [r["score"]["recall"] for r in records]
    inp = [r["usage"]["inputTokens"] for r in records]
    outp = [r["usage"]["outputTokens"] for r in records]
    wall = [r["wall_seconds"] for r in records]
    steps = [r["steps"] for r in records]
    submitted = sum(1 for r in records if r["submitted"])
    return {
        "n": n, "hits": hits, "hit_rate": round(hits / n, 3),
        "mean_recall": round(sum(recalls) / n, 3),
        "mean_input_tokens": round(sum(inp) / n),
        "mean_output_tokens": round(sum(outp) / n),
        "mean_wall_s": round(sum(wall) / n, 1),
        "mean_steps": round(sum(steps) / n, 1),
        "submit_rate": round(submitted / n, 3),
    }


def main(dirs):
    cells = load(dirs)
    tasks = sorted({t for t, _ in cells})
    arms = sorted({a for _, a in cells})
    per_arm = {a: [] for a in arms}
    rows = []
    for task in tasks:
        row = {"task": task}
        for arm in arms:
            recs = cells.get((task, arm), [])
            if recs:
                agg = aggregate(recs)
                row[arm] = agg
                per_arm[arm].extend(recs)
        rows.append(row)
    print(f"{'task':<28} " + "  ".join(f"{a}:hit/tokens/wall" for a in arms))
    for row in rows:
        line = f"{row['task']:<28} "
        parts = []
        for arm in arms:
            agg = row.get(arm)
            if agg:
                parts.append(f"{agg['hits']}/{agg['n']} {agg['mean_input_tokens']//1000}k {agg['mean_wall_s']}s")
            else:
                parts.append("-")
        print(line + "  ".join(parts))
    print()
    for arm in arms:
        agg = aggregate(per_arm[arm])
        print(f"ARM {arm}: hit_rate {agg['hits']}/{agg['n']} mean_recall {agg['mean_recall']} "
              f"input_tok {agg['mean_input_tokens']} output_tok {agg['mean_output_tokens']} "
              f"wall {agg['mean_wall_s']}s steps {agg['mean_steps']} submit {agg['submit_rate']}")
    return rows, per_arm


if __name__ == "__main__":
    main(sys.argv[1:] or ["bench/agentbench/results"])
