#!/usr/bin/env python3
"""Load and capacity model for RepoShard (stage 2, design-spec-v2 section 2.2).

Inputs are the stage 1 MEASURED values on the pinned fixture psf/requests at
76dfda3dbbe33933fa68700320ad889a3b97aa6a (1_blueprint/blueprint.md sections 7.4
and 7.6). The model scales them linearly in the repository multiplier N
(1x, 10x, 100x). Two quantities use a fixed term plus a variable term:
peak RSS of the build, and nothing else.

Every output is labelled by the table column:
  MEASURED   copied from an input
  COMPUTED   arithmetic on inputs in this file
  ESTIMATE   a linear extrapolation that was not run at that size

Run:  python models/capacity_model.py
Exit code 0 when every assertion holds (the assertions reproduce the stage 1
figures and the limit arithmetic).
"""

from __future__ import annotations

import sys

MULTIPLIERS = (1, 10, 100)

# MEASURED inputs (1x). Units in the key names.
BASE = {
    "files_head": 130,
    "python_files_head": 37,
    "non_merge_commits": 4885,
    "included_commits": 4883,
    "evolution_file_nodes": 395,
    "nodes_combined": 1048,
    "edges_combined": 2353,
    "co_change_edges": 1629,
    "bytes_combined": 753664,
    "bytes_three_shards": 815104,
    "rss_empty_store_mb": 34.5,       # MEASURED, empty store peak RSS (7.5)
    "rss_build_1x_mb": 53.7,          # MEASURED, three-shard build peak RSS (design-spec section 2.3; chosen layout)
    "rss_build_combined_fallback_1x_mb": 52.5,  # MEASURED, combined build peak RSS (7.5); fallback model only
    "index_seconds_1x": 1.136,        # COMPUTED in 7.4 from MEASURED extract and build parts
    "hash_bytes_sample": 192518,      # MEASURED, bytes hashed (7.6)
    "hash_seconds_sample": 0.000865,  # MEASURED, median of 10 (7.6)
    "pair_contributions_1x": 14657,   # MEASURED, S-13 (7.4)
    "source_bytes_head": 4451532,     # MEASURED, git ls-files at pinned commit (7.5)
}

# Limits from 7.4 (binding for the indexer).
LIMITS = {
    "files_head": 20000,
    "included_commits": 500000,
    "nodes": 500000,
    "edges": 500000,
    "shard_bytes": 536870912,          # 512 MiB
    "rss_mb": 2048,                    # 2 GiB
    "index_seconds": 1800,
    "pair_contributions": 5000000,
}


def scale_linear(value_1x: float, n: int) -> float:
    return value_1x * n


def rss_mb(n: int) -> float:
    # Chosen three-shard layout (OD-006 item 3). Fixed term = parent process baseline (ESTIMATE, proxy:
    # the empty-store peak RSS). Variable term = worker build RSS above that baseline at 1x (COMPUTED).
    # T-001 measures parent plus worker together; until then the sum is an ESTIMATE above 1x.
    fixed = BASE["rss_empty_store_mb"]
    variable_1x = BASE["rss_build_1x_mb"] - fixed
    return fixed + variable_1x * n


def rss_fallback_mb(n: int) -> float:
    # Fallback combined-store layout, kept only for comparison (OD-006 item 3).
    fixed = BASE["rss_empty_store_mb"]
    variable_1x = BASE["rss_build_combined_fallback_1x_mb"] - fixed
    return fixed + variable_1x * n


def hash_ms_per_call(n: int) -> float:
    # Every tool call hashes every shard (7.6). Rate is measured on a sample; bytes scale linearly.
    rate = BASE["hash_bytes_sample"] / BASE["hash_seconds_sample"]  # bytes per second
    shard_bytes = scale_linear(BASE["bytes_three_shards"], n)
    return shard_bytes / rate * 1000.0


def pair_contributions(n: int) -> float:
    return scale_linear(BASE["pair_contributions_1x"], n)


def model_rows():
    rows = []
    for n in MULTIPLIERS:
        rows.append({
            "N": n,
            "files_head": scale_linear(BASE["files_head"], n),
            "included_commits": scale_linear(BASE["included_commits"], n),
            "nodes": scale_linear(BASE["nodes_combined"], n),
            "edges": scale_linear(BASE["edges_combined"], n),
            "shard_bytes_combined": scale_linear(BASE["bytes_combined"], n),
            "shard_bytes_three": scale_linear(BASE["bytes_three_shards"], n),
            "rss_mb": rss_mb(n),
            "rss_fallback_mb": rss_fallback_mb(n),
            "index_seconds": scale_linear(BASE["index_seconds_1x"], n),
            "hash_ms_per_call": hash_ms_per_call(n),
            "pair_contributions": pair_contributions(n),
        })
    return rows


def utilisation(row) -> dict:
    return {
        "files_head": row["files_head"] / LIMITS["files_head"],
        "included_commits": row["included_commits"] / LIMITS["included_commits"],
        "nodes": row["nodes"] / LIMITS["nodes"],
        "edges": row["edges"] / LIMITS["edges"],
        "shard_bytes": row["shard_bytes_three"] / LIMITS["shard_bytes"],
        "rss_mb": row["rss_mb"] / LIMITS["rss_mb"],
        "rss_fallback_mb": row["rss_fallback_mb"] / LIMITS["rss_mb"],
        "index_seconds": row["index_seconds"] / LIMITS["index_seconds"],
        "pair_contributions": row["pair_contributions"] / LIMITS["pair_contributions"],
    }


def check_assertions(rows) -> list[str]:
    failures = []

    def expect(label, got, want, tol=1e-6):
        if abs(got - want) > tol * max(1.0, abs(want)):
            failures.append(f"{label}: got {got}, want {want}")

    by_n = {r["N"]: r for r in rows}
    # Chosen three-shard RSS, recalculated from the measured 53.7 MB 1x baseline (OD-006 item 3).
    expect("rss three-shard 1x", round(by_n[1]["rss_mb"], 1), 53.7)
    expect("rss three-shard 10x", round(by_n[10]["rss_mb"], 1), 226.5)
    expect("rss three-shard 100x", round(by_n[100]["rss_mb"], 1), 1954.5)
    # Fallback combined-store RSS keeps the stage 1 figures (7.4 table and text).
    expect("rss fallback 10x", round(by_n[10]["rss_fallback_mb"], 1), 214.5)
    expect("rss fallback 100x", round(by_n[100]["rss_fallback_mb"], 1), 1834.5)
    expect("nodes 10x", by_n[10]["nodes"], 10480)
    expect("nodes 100x", by_n[100]["nodes"], 104800)
    expect("edges 10x", by_n[10]["edges"], 23530)
    expect("edges 100x", by_n[100]["edges"], 235300)
    expect("shard bytes combined 10x", by_n[10]["shard_bytes_combined"], 7536640)
    expect("shard bytes combined 100x", by_n[100]["shard_bytes_combined"], 75366400)
    expect("shard bytes three 100x", by_n[100]["shard_bytes_three"], 81510400)
    expect("pair contributions 100x", round(by_n[100]["pair_contributions"]), 1465700)
    expect("hash ms 1x", round(by_n[1]["hash_ms_per_call"], 2), 3.66, tol=0.01)
    expect("index seconds 100x", round(by_n[100]["index_seconds"], 1), 113.6)
    # The 5,000,000 pair budget is 3.4 times the 100x model (7.4).
    expect("pair budget ratio", round(LIMITS["pair_contributions"] / by_n[100]["pair_contributions"], 1), 3.4)
    return failures


def fmt(v) -> str:
    if isinstance(v, float) and abs(v) < 10 and v != int(v):
        return f"{v:.3f}"
    if isinstance(v, float):
        return f"{v:,.1f}"
    return f"{v:,}"


def main() -> int:
    rows = model_rows()
    print("Model inputs: MEASURED values from 1_blueprint/blueprint.md sections 7.4 to 7.6, fixture psf/requests at 76dfda3.")
    print("Scaling: linear in N except RSS = 34.5 MB parent baseline (ESTIMATE proxy) + 19.2 MB x N for the chosen three-shard layout")
    print("(COMPUTED from the 53.7 MB MEASURED 1x value). Fallback combined store: 34.5 MB + 18.0 MB x N (COMPUTED from 52.5 MB).")
    print()
    print("| Quantity | 1x | 10x | 100x | Limit | Utilisation at 100x | Label |")
    print("|---|---|---|---|---|---|---|")
    limit_rows = [
        ("files at HEAD", "files_head", LIMITS["files_head"], "files_head"),
        ("included commits", "included_commits", LIMITS["included_commits"], "included_commits"),
        ("nodes, combined", "nodes", LIMITS["nodes"], "nodes"),
        ("edges, combined", "edges", LIMITS["edges"], "edges"),
        ("shard bytes, three shards", "shard_bytes_three", LIMITS["shard_bytes"], "shard_bytes"),
        ("peak RSS of build (MB), three shards", "rss_mb", LIMITS["rss_mb"], "rss_mb"),
        ("peak RSS of build (MB), combined fallback", "rss_fallback_mb", LIMITS["rss_mb"], "rss_fallback_mb"),
        ("index seconds", "index_seconds", LIMITS["index_seconds"], "index_seconds"),
        ("pair contributions", "pair_contributions", LIMITS["pair_contributions"], "pair_contributions"),
    ]
    util = utilisation(rows[-1])
    for label, key, limit, ukey in limit_rows:
        label_tag = "MEASURED at 1x, ESTIMATE above" if key not in ("rss_mb", "rss_fallback_mb", "index_seconds") else "COMPUTED from MEASURED and ESTIMATE"
        vals = [fmt(r[key]) for r in rows]
        print(f"| {label} | {vals[0]} | {vals[1]} | {vals[2]} | {limit:,} | {util[ukey] * 100:.1f} percent | {label_tag} |")
    print()
    print(f"Per-call hash of three shards: {fmt(rows[0]['hash_ms_per_call'])} ms at 1x, "
          f"{fmt(rows[1]['hash_ms_per_call'])} ms at 10x, {fmt(rows[2]['hash_ms_per_call'])} ms at 100x "
          "(COMPUTED from the MEASURED hash rate; linear in bytes is ESTIMATE above 1x).")
    closest = max(util.items(), key=lambda kv: kv[1])
    print(f"First limit to bind as N grows: {closest[0]} at {closest[1] * 100:.1f} percent of its limit at 100x (COMPUTED).")
    failures = check_assertions(rows)
    if failures:
        print("ASSERTION FAILURES:")
        for f in failures:
            print("  " + f)
        return 1
    print("All assertions hold: the model reproduces the stage 1 figures.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
