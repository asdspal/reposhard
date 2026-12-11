#!/usr/bin/env python3
"""Spike SP-5 (OD-003 item 9, OD-012 item 13): population sizes on psf/requests.

Counts on the pinned clone at 76dfda3dbbe33933fa68700320ad889a3b97aa6a:
  S-5a: symbols with at least one direct caller and one direct test
  S-5b: Python-Python pairs with count 3 or more and no direct IMPORTS link

A count below 30 is recorded as ADVERSE (T-020 or T-023) through
scripts/disposition.py and the exit code is 0; the sample is not shrunk.
"""

import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

PINNED = "76dfda3dbbe33933fa68700320ad889a3b97aa6a"


def main(argv):
    if len(argv) < 2 or not os.path.isdir(os.path.join(argv[1], ".git")):
        print("usage: sp5_population.py <clone-of-psf/requests>", file=sys.stderr)
        return 2
    clone = argv[1]
    sha = subprocess.run(["git", "-C", clone, "rev-parse", "HEAD"],
                         check=True, capture_output=True, text=True).stdout.strip()
    print(f"pinned sha: {sha}")
    if sha != PINNED:
        print(f"FAIL: clone is at {sha}, not {PINNED}", file=sys.stderr)
        return 1

    from reposhard.indexer import index

    with tempfile.TemporaryDirectory() as out:
        print("indexing (full history; this takes a moment)...")
        index(clone, out)

        import relate
        db = relate.connect(os.path.join(out, "deps.rl"))
        s5a = next(iter(db.execute(
            "MATCH (s:Symbol) WHERE EXISTS { MATCH (c:Symbol)-[:CALLS]->(s) } "
            "AND EXISTS { MATCH (s)-[:TESTED_BY]->(:Test) } "
            "RETURN count(s) AS c")))["c"]
        db.close()

        db = relate.connect(os.path.join(out, "evolution.rl"))
        pairs = list(db.execute(
            "MATCH (a:File)-[r:CO_CHANGED_WITH]->(b:File) "
            "RETURN a.path AS pa, b.path AS pb, r.count AS count"))
        db.close()

        db = relate.connect(os.path.join(out, "deps.rl"))
        linked = set()
        for row in db.execute(
                "MATCH (x:File)-[:IMPORTS]->(y:File) RETURN x.path AS x, y.path AS y"):
            linked.add((row["x"], row["y"]))
            linked.add((row["y"], row["x"]))
        db.close()

    py_pairs = [p for p in pairs if p["pa"].endswith(".py") and p["pb"].endswith(".py")]
    s5b = sum(1 for p in py_pairs if (p["pa"], p["pb"]) not in linked)

    print(f"S-5a symbols with a direct caller and a direct test: {s5a}")
    print(f"S-5b python pairs count>=3 without a direct IMPORTS link: {s5b}")
    print(f"(co-change pairs total: {len(pairs)}, python-python: {len(py_pairs)})")

    adverse = []
    if s5a < 30:
        adverse.append(("T-020", s5a))
    if s5b < 30:
        adverse.append(("T-023", s5b))
    evidence = os.environ.get("SP5_EVIDENCE", "plan/evidence/M2.10.txt")
    for tag, count in adverse:
        print(f"ADVERSE {tag}: count {count} below 30; recording through scripts/disposition.py")
        subprocess.run(
            [sys.executable, "scripts/disposition.py", evidence, "SP-5", "ADVERSE",
             f"{tag} population count {count} below 30 on the pinned clone (sample not shrunk)"],
            check=False)
    print("RESULT", "PASS" if not adverse else "ADVERSE")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
