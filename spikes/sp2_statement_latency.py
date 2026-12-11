#!/usr/bin/env python3
"""Spike SP-2: time the blast seed and candidate statements at N symbols.

Usage: sp2_statement_latency.py N [--build]

The timing run refuses to start (exit 2) when the store for N symbols is not
built yet. Build it first with --build, then rerun without the flag.
Python 3.9 syntax (A-101).
"""

import os
import statistics
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import relate  # noqa: E402

import reposhard_statements  # noqa: E402

P95_LIMIT_MS = 5000
SAMPLES = 30


def store_path(n):
    return "/tmp/sp2-store/symbols_{}.rl".format(n)


def build(n):
    path = store_path(n)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    db = relate.connect(path)
    db.execute("CREATE INDEX IF NOT EXISTS relate_Symbol__id FOR (n:Symbol) ON (n.id)")
    t0 = time.perf_counter()
    file_rows = [{"path": "pkg/mod_{}.py".format(i)} for i in range(n // 10)]
    db.execute("UNWIND $rows AS r CREATE (:File {path: r.path})", {"rows": file_rows})
    batch = 5000
    for start in range(0, n, batch):
        rows = [
            {
                "id": "py:pkg/mod_{}.py:f_{}:function:{:08x}".format(i // 10, i, i),
                "name": "f_{}".format(i),
                "file": "pkg/mod_{}.py".format(i // 10),
                "sig": "f_{}(x: int) -> int".format(i),
                "line": 10 + i % 200,
                "col": 4,
            }
            for i in range(start, min(start + batch, n))
        ]
        db.execute(
            "UNWIND $rows AS r MATCH (f:File {path: r.file}) "
            "CREATE (:Symbol {id: r.id, name: r.name, signature: r.sig, "
            "start_line: r.line, start_column: r.col})-[:DEFINED_IN]->(f)",
            {"rows": rows},
        )
    call_rows = [
        {"a": "py:pkg/mod_{}.py:f_{}:function:{:08x}".format(i // 10, i, i),
         "b": "py:pkg/mod_{}.py:f_{}:function:{:08x}".format((i + 1) // 10, i + 1, i + 1),
         "line": 20, "col": 8}
        for i in range(0, n - 1, 50)
    ]
    db.execute(
        "UNWIND $rows AS r MATCH (a:Symbol {id: r.a}), (b:Symbol {id: r.b}) "
        "CREATE (a)-[:CALLS {line: r.line, column: r.col}]->(b)",
        {"rows": call_rows},
    )
    print("built {} symbols in {:.1f}s".format(n, time.perf_counter() - t0))
    db.close()


def time_statement(db, name, params):
    samples = []
    for _ in range(SAMPLES):
        cur = db.cursor()
        t0 = time.perf_counter()
        reposhard_statements.run(cur, name, params)
        samples.append((time.perf_counter() - t0) * 1000)
    samples.sort()
    return samples


def p95(samples):
    idx = int(0.95 * len(samples)) - 1
    return samples[max(idx, 0)]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    n = int(args[0]) if args else 50000
    if "--build" in sys.argv:
        build(n)
        return 0
    path = store_path(n)
    if not os.path.exists(path):
        print("error: graph not built; run with --build first", file=sys.stderr)
        return 2
    db = relate.connect(path, read_only=True)
    mid = n // 2
    cases = {
        "seed_symbol": {"sid": "py:pkg/mod_{}.py:f_{}:function:{:08x}".format(mid // 10, mid, mid)},
        "decl": {"cid": "py:pkg/mod_{}.py:f_{}:function:{:08x}".format(mid // 10, mid, mid)},
        "candidates": {"qname": "f_{}".format(mid), "path": "pkg/mod_{}.py".format(mid // 10)},
        "calls_into": {"xid": "py:pkg/mod_{}.py:f_{}:function:{:08x}".format((mid + 1) // 10, mid + 1, mid + 1)},
    }
    worst = 0.0
    lines = []
    for name, params in cases.items():
        samples = time_statement(db, name, params)
        p = p95(samples)
        mean = statistics.mean(samples)
        worst = max(worst, p)
        lines.append("{}: p95={:.3f} ms mean={:.3f} ms samples={}".format(name, p, mean, len(samples)))
    for line in lines:
        print(line)
    db.close()
    ok = worst < P95_LIMIT_MS
    print("SP2_LATENCY={} worst_p95={:.3f} ms limit={} ms".format("PASS" if ok else "FAIL", worst, P95_LIMIT_MS))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
