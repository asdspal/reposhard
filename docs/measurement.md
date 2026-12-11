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
