"""Extended analysis: per-rep hit rates, navigation efficiency, cost tables."""
import json
import sys
from collections import defaultdict
from pathlib import Path


def gold_contact(rec):
    """First tool-call index (1-based) at which the episode touched a gold file:
    a read_file of a gold path, or a blast/orient row naming one."""
    gold = set(rec["gold"])
    idx = 0
    for ev in rec["transcript"]:
        if ev["role"] != "assistant":
            continue
        for tc in ev["tool_calls"]:
            idx += 1
            p = tc["input"].get("path", "")
            if p in gold:
                return idx
    return None


def load(d):
    cells = defaultdict(list)
    for path in sorted(Path(d).glob("*.json")):
        rec = json.loads(path.read_text())
        rec["_contact"] = gold_contact(rec)
        cells[(rec["task_id"], rec["arm"])].append(rec)
    return cells


def stats(recs):
    n = len(recs)
    hits = sum(r["score"]["hit"] for r in recs)
    contacts = [r["_contact"] for r in recs if r["_contact"] is not None]
    inp = [r["usage"]["inputTokens"] + r["usage"]["outputTokens"] for r in recs]
    succ_inp = [r["usage"]["inputTokens"] + r["usage"]["outputTokens"]
                for r in recs if r["score"]["hit"]]
    return {
        "n": n, "hits": hits,
        "hit_rate": hits / n,
        "contact_rate": len(contacts) / n,
        "mean_contact_step": round(sum(contacts) / len(contacts), 1) if contacts else None,
        "mean_tokens": round(sum(inp) / n),
        "total_tokens": sum(inp),
        "mean_tokens_success": round(sum(succ_inp) / len(succ_inp)) if succ_inp else None,
    }


def main(d="bench/agentbench/results-final"):
    cells = load(d)
    arms = sorted({a for _, a in cells})
    tasks = sorted({t for t, _ in cells})
    out = {"per_task": {}, "per_arm": {}}
    for arm in arms:
        allrecs = []
        for task in tasks:
            recs = cells.get((task, arm), [])
            allrecs.extend(recs)
            out["per_task"].setdefault(task, {})[arm] = stats(recs) if recs else None
        out["per_arm"][arm] = stats(allrecs)
    print(f"{'arm':<8} {'hit_rate':>9} {'contact':>8} {'contact_step':>12} {'mean_tok':>9} {'tok/success':>11}")
    for arm in arms:
        s = out["per_arm"][arm]
        print(f"{arm:<8} {s['hits']}/{s['n']:<6} {s['contact_rate']:>8.2f} "
              f"{s['mean_contact_step']!s:>12} {s['mean_tokens']:>9} {s['mean_tokens_success']!s:>11}")
    print()
    for task in tasks:
        bits = []
        for arm in arms:
            s = out["per_task"][task].get(arm)
            bits.append(f"{arm}:{s['hits']}/{s['n']}" if s else f"{arm}:-")
        print(f"{task:<28} " + "  ".join(bits))
    return out


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "bench/agentbench/results-final")
