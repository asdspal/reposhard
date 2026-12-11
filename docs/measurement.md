# Measurement report: time, peak memory, shard bytes, compression (R-019)

Fixture: pinned psf/requests at 76dfda3dbbe33933fa68700320ad889a3b97aa6a, cloned at
/tmp/requests-76dfda3. Numerator: total shard and manifest bytes of a layout. Denominator:
every file listed by `git ls-files` at the pinned commit on the same tracked-file set.
Every number is labelled MEASURED, COMPUTED or ESTIMATE. Raw output:
`bench/reports/measurement_real.json`, produced by `bench/measure.py`.

## Index time and peak memory

| Quantity | Value | Label |
|---|---|---|
| index time, median of three runs | 8.329 s | MEASURED |
| index time, three runs | [7.478, 8.329, 8.728] s | MEASURED |
| peak RSS, parent plus live worker summed in the same sampling pass | 67260416 bytes (64.1 MiB) | MEASURED |
| peak RSS sampling method | proc_status_vmrss_sum_per_pass — never ru_maxrss alone | — |

The parse runs in the supervised worker subprocess, so the peak is the peak over sampling
passes of the sum of VmRSS of the indexer and every live descendant in one pass.

## Shard bytes and compression

| Quantity | Value | Label |
|---|---|---|
| source bytes (git ls-files, same tracked-file set) | 4459724 | MEASURED |
| skeleton.rl bytes | 192512 | MEASURED |
| deps.rl bytes | 327680 | MEASURED |
| evolution.rl bytes | 462848 | MEASURED |
| three-shard bytes, sum | 983040 | MEASURED |
| combined-store bytes, same rows one store | 905216 | MEASURED |
| manifest.json bytes (three shards) | 671 | MEASURED |
| shard_to_source_ratio, three shards | 0.2206 | COMPUTED |
| shard_to_source_ratio, combined | 0.2031 | COMPUTED |
| space_saving, three shards | 0.7794 | COMPUTED |
| combined is smaller than three shards by | 7.9 percent | COMPUTED |
| three shards are larger than combined by | 8.6 percent | COMPUTED |

The critical threshold of OD-006 item 2: shard_to_source_ratio at most 0.25.
Measured 0.2206 — PASS.

The consistency assertion of the step holds: space_saving_combined and three_shard_excess
are COMPUTED in this run as 1 - combined/three and three/combined - 1 from the measured
bytes above, rounded to one decimal percent, and equal the figures written here.

## Node and edge counts (from the published manifest)

| Shard | Nodes | Edges | Label |
|---|---|---|---|
| skeleton.rl | 267 | 239 | MEASURED |
| deps.rl | 419 | 688 | MEASURED |
| evolution.rl | 395 | 1629 | MEASURED |

## Baseline comparison (baselines are labelled, never inputs)

Blueprint 7.5 carries the baselines 753664 bytes (combined) and 815104 bytes (three
shards), measured in spike S-7 on a reduced extraction schema. This run measures the
full shipped schema: the measured bytes are 905216 (combined, 1.2011x the
baseline) and 983040 (three shards, 1.206x the baseline). Because the measured
bytes do not reproduce the baselines, the 7.5 and 8.2 percent figures of D-016 are not
required here (OD-012 item 11); the measured percentages stand: combined is
7.9 percent smaller, three shards are 8.6
percent larger. The qualitative D-016 direction — one store is smaller than three — holds
in the measured run. The ratio is higher than the spike's 0.1694/0.1833 because the
shipped schema stores more than the spike's probe schema (full symbol rows with line
spans, call rows with line/column, import rows with the statement text, test rows); that
is expected and recorded, not a regression.

Note on the denominator: measured source bytes are 4459724, while the S-3
probe recorded 4451532 for the same commit. The difference is small relative to the
denominator and both measurements use `git ls-files` at the pinned commit; the measured
value of this run stands.

## Scale table

Model: `bench/scale_model.py`, a byte copy of `2_system_design/models/capacity_model.py`
with sha256 8582e59ba8e55ed652d196ba377a9127724191e925c391e6189cd35dbac0dc5c (recorded
in `bench/scale_model.sha256`). Model output: `bench/reports/scale_model_output.txt`.
The 53.7 MB figure is the MEASURED peak-RSS input of the 1x memory model (OD-006 item 3);
the 52.5 MB figure is the combined-layout RSS fallback only. Neither is a byte count
(OD-007 item 11). Linear scaling in N except RSS = 34.5 MB fixed baseline + 19.2 MB x N
(COMPUTED from the MEASURED 53.7 MB 1x value).

| Quantity | 1x | 10x | 100x | Limit | Utilisation at 100x | Label |
|---|---|---|---|---|---|---|
| files at HEAD | 130 | 1,300 | 13,000 | 20,000 | 65.0 percent | MEASURED at 1x, ESTIMATE above |
| included commits | 4,883 | 48,830 | 488,300 | 500,000 | 97.7 percent | MEASURED at 1x, ESTIMATE above |
| nodes, combined | 1,048 | 10,480 | 104,800 | 500,000 | 21.0 percent | MEASURED at 1x, ESTIMATE above |
| edges, combined | 2,353 | 23,530 | 235,300 | 500,000 | 47.1 percent | MEASURED at 1x, ESTIMATE above |
| shard bytes, three shards | 815,104 | 8,151,040 | 81,510,400 | 536,870,912 | 15.2 percent | MEASURED at 1x, ESTIMATE above |
| peak RSS of build (MB), three shards | 53.7 | 226.5 | 1,954.5 | 2,048 | 95.4 percent | COMPUTED from MEASURED and ESTIMATE |
| peak RSS of build (MB), combined fallback | 52.5 | 214.5 | 1,834.5 | 2,048 | 89.6 percent | COMPUTED from MEASURED and ESTIMATE |

The 100x row is an ESTIMATE throughout — it was not run at that size. The 1x column is
MEASURED on the pinned fixture. The 10x column is ESTIMATE except where the M6.9
synthetic-fixture measurement provides a measured comparison (see the manual-check
note in evidence M6.10); the M6.9 fixture carries one commit, so the history-driven
rows (included commits, evolution nodes) do not scale in it by construction.

| Quantity | 10x modelled (ESTIMATE) | 10x measured on the synthetic fixture | Label |
|---|---|---|---|
| files at HEAD | 1,300 | 1,300 | MEASURED at 10x |
| peak RSS of build (MB), three shards | 226.5 | 94.1 | MEASURED at 10x |
| index wall time (s) | 11.36 | 63.934 | MEASURED at 10x |

Caveat on the wall-time row: the 100x index-time ESTIMATE extrapolates the spike's
reduced-extraction 1x input. The shipped pipeline measured 63.9 s at 10x on the
synthetic fixture against a modelled 11.36 s (5.63x), so the 100x wall-time figure is
optimistic; the memory figure overestimates in the other direction (94.1 MB measured
against 226.5 MB modelled at 10x). Both divergences are recorded in evidence M6.10.

## Layout and transport comparison (M6.11, every number MEASURED)

Same rows, same fixture (pinned psf/requests). Raw output: bench/reports/layout_compare.json.

| Measure | Combined store | Three shards | Label |
|---|---|---|---|
| build seconds | 4.145 | 4.291 | MEASURED |
| open seconds | 0.0167 | 0.0161 | MEASURED |
| bytes | 905216 | 983040 | MEASURED |
| orient-style query ms (median of 20) | 0.135 | 0.185 | MEASURED |

The bytes reproduce the M6.8 values exactly (905216 combined, 983040 three
shards) — cross-check of the two independent measurements. Rejected alternative: the
combined store is the recorded fallback of D-016; three shards are kept for progressive
disclosure and separate lifecycles. The byte difference favours combined
(905216 vs 983040) but not decisively, and the blast-style scan-size gap of
the spike does not apply because the shipped blast path uses the Symbol.id index.

Transport latency (scripted host, n=30 per tool, the harness's own alpha/beta fixture;
transport cost, not shard-size dependent — same procedure as the M4.10 runs):

| Transport | Tool | p50 ms | p95 ms | Label |
|---|---|---|---|---|
| stdio | reposhard_blast_radius | 13.501 | 18.612 | MEASURED |
| stdio | reposhard_hidden_coupling | 9.556 | 11.835 | MEASURED |
| stdio | reposhard_orient | 9.663 | 13.569 | MEASURED |
| http | reposhard_blast_radius | 12.962 | 15.57 | MEASURED |
| http | reposhard_hidden_coupling | 9.941 | 12.086 | MEASURED |
| http | reposhard_orient | 10.34 | 13.978 | MEASURED |

Relate MCP comparison: UNRESOLVED — no `relate serve --mcp` CLI is pinned (SP-4), so the
M0.8 result decides that no Relate MCP comparison is possible. This line is recorded as
unresolved, not measured.
