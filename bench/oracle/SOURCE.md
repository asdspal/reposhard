# Benchmark oracle source (M6.1, written before selection)

- Dataset: SWE-bench/SWE-bench_Verified at revision 78f471bf655a3137b2e8a75af1501690ec009ec3
- File: data/test-00000-of-00001.parquet
- SHA-256: 030cfd7f2a704c4c0226e7f104c725a3b41230b1d3517f9c915ad7ea5be3fa25 (6304616 bytes)
- Download command:
  curl -fL -o bench/oracle/data/swe-bench-verified-test.parquet https://huggingface.co/datasets/SWE-bench/SWE-bench_Verified/resolve/78f471bf655a3137b2e8a75af1501690ec009ec3/data/test-00000-of-00001.parquet
  The parquet is git-ignored (bench/oracle/data/); it is not committed.
- License: the dataset card gives no license statement, so no metadata is
  vendored beyond the oracle derivations of bench/oracle/<task_id>.json,
  which carry only file paths and derivation fields from the patch rows.
- Sources: https://huggingface.co/datasets/SWE-bench/SWE-bench and
  https://github.com/OpenAgentsInc/swe-bench-verified/blob/main/dataset_info.md (OD-009 item 2)

Repository choice (deterministic rule of OD-014 item 5): eligible repository
names sorted; the first repository with at least 10 qualifying instances is
chosen. An instance qualifies when its base commit is a 40-character hash and
FAIL_TO_PASS is non-empty. Result: astropy/astropy with 22 qualifying
instances. Selection: the first 10 qualifying instances by instance_id whose
base commit is present in the clone:

astropy__astropy-12907, astropy__astropy-13033, astropy__astropy-13236,
astropy__astropy-13398, astropy__astropy-13453, astropy__astropy-13579,
astropy__astropy-13977, astropy__astropy-14096, astropy__astropy-14182,
astropy__astropy-14309
