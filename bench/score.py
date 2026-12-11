#!/usr/bin/env python3
"""Scoring: expected-target recall, success, UTF-8 bytes, and tiktoken tokens (M6.4).

Verifies every oracle file against SHA256SUMS before scoring and refuses to score
on a mismatch. Success means every expected code target appears in the aggregated
arm output. non_code targets are counted in their own column and never decide
success. Bytes are the UTF-8 length of returned output; tokens use tiktoken 0.14.0
with cl100k_base after checking the cached encoding file against the pinned sha256
(spike S-10).
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

PINNED_ENCODING_SHA256 = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
PINNED_TIKTOKEN = "0.14.0"


def cache_dirs():
    """Resolve the tiktoken cache directory exactly as tiktoken.load.read_file_cached does."""
    import os
    import tempfile
    if os.environ.get("TIKTOKEN_CACHE_DIR"):
        return [os.environ["TIKTOKEN_CACHE_DIR"]]
    if os.environ.get("DATA_GYM_CACHE_DIR"):
        return [os.environ["DATA_GYM_CACHE_DIR"]]
    return [os.path.join(tempfile.gettempdir(), "data-gym-cache")]


def check_encoding():
    """Verify tiktoken version and hash the cached encoding file against the pin (S-10)."""
    import glob
    import hashlib
    import os

    import tiktoken
    if tiktoken.__version__ != PINNED_TIKTOKEN:
        return None, f"tiktoken version {tiktoken.__version__} != pin {PINNED_TIKTOKEN}"
    enc = tiktoken.get_encoding("cl100k_base")
    found = None
    for base in cache_dirs():
        for path in glob.glob(os.path.join(base, "*")):
            if os.path.isfile(path) and \
                    hashlib.sha256(Path(path).read_bytes()).hexdigest() == PINNED_ENCODING_SHA256:
                found = path
                break
    if found is None:
        return None, "cached encoding file with the pinned sha256 not found"
    return enc, None


def verify_oracle(oracle_dir):
    """Return {name: oracle} when every file matches SHA256SUMS, else raise SystemExit."""
    oracle_dir = Path(oracle_dir)
    sums = {}
    for line in (oracle_dir / "SHA256SUMS").read_text().splitlines():
        line = line.strip()
        if line:
            digest, name = line.split(None, 1)
            sums[name.strip()] = digest
    oracles = {}
    errors = []
    for name, want in sorted(sums.items()):
        path = oracle_dir / name
        if not path.exists():
            errors.append(f"missing oracle file {name}")
            continue
        got = hashlib.sha256(path.read_bytes()).hexdigest()
        if got != want:
            errors.append(f"oracle hash mismatch: {name}")
        else:
            oracles[name.removesuffix(".json")] = json.loads(path.read_text())
    if errors:
        raise SystemExit("oracle verification failed: " + "; ".join(errors))
    return oracles


def score_rows(oracles, results, enc):
    rows = []
    totals = {"bytes": 0, "tokens": 0}
    for result in results:
        oracle = oracles.get(result["task_id"])
        if oracle is None:
            rows.append({"task_id": result["task_id"], "arm": result["arm"],
                         "success": False, "failure_reason": "no_oracle", "missing": [],
                         "non_code_targets": 0, "bytes": 0, "tokens": 0})
            continue
        code_targets = [e["path"] for e in oracle["expected_source_files"] if e["kind"] == "code"]
        non_code = len([e for e in oracle["expected_source_files"] if e["kind"] != "code"])
        found = set(result["targets_found"])
        missing = [t for t in code_targets if t not in found]
        output_text = result["output_text"]
        nbytes = len(output_text.encode("utf-8"))
        ntokens = len(enc.encode(output_text))
        totals["bytes"] += nbytes
        totals["tokens"] += ntokens
        if not missing:
            reason = None
        elif result.get("budget_exhausted"):
            reason = "budget_exhausted"
        else:
            reason = "missing_target"
        rows.append({
            "task_id": result["task_id"], "arm": result["arm"],
            "success": not missing,
            "failure_reason": reason,
            "missing": missing,
            "non_code_targets": non_code,
            "bytes": nbytes,
            "tokens": ntokens,
        })
    return rows, totals


def score(oracle_dir, results_path):
    started = time.monotonic()
    enc, enc_error = check_encoding()
    if enc_error:
        raise SystemExit("encoding check failed: " + enc_error)
    oracles = verify_oracle(oracle_dir)
    results = []
    for line in Path(results_path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            results.append(json.loads(line))
    rows, totals = score_rows(oracles, results, enc)
    failures = {}
    for row in rows:
        if row["failure_reason"]:
            failures[row["failure_reason"]] = failures.get(row["failure_reason"], 0) + 1
    report = {
        "oracle_hash_check": "pass",
        "encoding_sha256": PINNED_ENCODING_SHA256,
        "encoding_hash_check": "pass",
        "task_rows": len(rows),
        "successes": sum(1 for r in rows if r["success"]),
        "failures": failures,
        "total_bytes": totals["bytes"],
        "total_tokens": totals["tokens"],
        "wall_seconds": round(time.monotonic() - started, 3),
        "rows": rows,
    }
    return report


def main():
    parser = argparse.ArgumentParser(description="score benchmark arm results against the frozen oracle")
    parser.add_argument("--oracle-dir", required=True)
    parser.add_argument("--results", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    report = score(args.oracle_dir, args.results)
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"rows: {report['task_rows']} successes: {report['successes']} "
          f"failures: {sum(report['failures'].values())} "
          f"bytes: {report['total_bytes']} tokens: {report['total_tokens']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
