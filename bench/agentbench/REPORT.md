# Agent-ability evaluation — report

Does RepoShard measurably improve a real coding agent? Yes — on the tasks
that are actually hard. Method in [METHOD.md](METHOD.md): one real LLM
(Claude Haiku 4.5, Bedrock), the frozen 10-task astropy selection, three
navigation toolsets, 3 repetitions per cell, 90 episodes, USD 14.60 total
in Bedrock tokens (13.4M input + 0.24M output).

## Results (hits x/3 per cell; a hit = a gold patch file in the submission)

| task | grep+read | shard+read | both |
|---|---|---|---|
| 12907 | 3/3 | 2/3 | 3/3 |
| 13033 | 3/3 | 3/3 | 3/3 |
| 13236 | 3/3 | 2/3 | 3/3 |
| 13398 | 0/3 | 3/3 | 0/3 |
| 13453 | 1/3 | 1/3 | 0/3 |
| 13579 | 1/3 | 3/3 | 2/3 |
| 13977 | 2/3 | 2/3 | 3/3 |
| 14096 | 1/3 | 1/3 | 0/3 |
| 14182 | 3/3 | 3/3 | 3/3 |
| 14309 | 3/3 | 3/3 | 3/3 |
| **total** | **20/30** | **23/30** | **20/30** |

## What the numbers say

**1. On easy tasks everything works; the difference is the hard tasks.**
When the issue text names the guilty module (12907, 13033, 14182, 14309),
every arm localizes it. The arms separate on tasks that require discovering
code whose location is not in the issue:

- **13398** (ITRS/AltAz frame transforms, 4 gold files): shard **3/3**, grep **0/3**,
  both **0/3** — complete separation. The grep agent never once finds
  `itrs_observed_transforms.py`; the shard agent orients on the concept
  (`"ITRS AltAz HADec transformation"`) and reads the right files within minutes.
- **13579** (sliced WCS): shard **3/3**, grep **1/3**.

**2. Tool-choice inertia is real and measurable.** In the `both` arm — same
model, strictly more tools — the agent called grep **204** times and
reposhard_orient **4** times across 30 episodes (blast/hidden: zero). Its
results are statistically indistinguishable from grep-only, including 0/3 on
13398 where shard-only goes 3/3. The capability only materializes when the
agent actually orients — which is why RepoShard is designed shard-first, and
why adoption ergonomics matter as much as the index.

**3. The value is capability, not token cost.** Mean tokens per successful
localization: grep 116k, shard 144k. On easy tasks the costs are within noise
of each other; on hard tasks grep is cheaper only because it fails fast and
gives up. Paying 20-40% more tokens to succeed on tasks that are otherwise
0/3 is the trade the numbers support.

## Honest limitations

- Localization, not patching: we do not measure whether the fix would be correct.
- One small model at one temperature. A larger model might choose tools better
  (less inertia) — untested here.
- n=3 per cell bounds but does not eliminate noise; per-task differences of 1/3
  (12907, 13236, 13453, 13977, 14096) are within noise and not claimed.
- Episodes are single-shot with a 20-tool-call cap; real agent runs are longer.

## Reproduce

See METHOD.md. Result files with full transcripts are in `results-final/`;
`analyze2.py` regenerates every table in this report from them.
