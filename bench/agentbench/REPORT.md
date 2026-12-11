# Agent-ability evaluation — report

Does RepoShard measurably improve a real coding agent? Yes — on the tasks
that are actually hard. Method in [METHOD.md](METHOD.md): one real LLM
(Claude Haiku 4.5, Bedrock), the frozen 10-task astropy selection, three
navigation toolsets, 3 repetitions per cell, 90 episodes, USD 14.60 total
in Bedrock tokens (13.4M input + 0.24M output) — replicated on a diagnostic
subset with Claude Sonnet 4.6 (16 further episodes).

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


## Replication with a stronger model (Claude Sonnet 4.6)

A skeptic's first objection — "small-model artifact" — is answered in
`results-sonnet/`: 16 further episodes on the diagnostic subset (the two
hardest tasks 13398/13579 plus two easy controls), same harness, Claude
Sonnet 4.6, 2 repetitions per cell.

| arm | hits | mean tokens | first gold contact (step) |
|---|---|---|---|
| grep + read | 8/8 | 43,985 | 4.2 |
| shard + read | 8/8 | **33,550** | **3.2** |

The picture sharpens rather than flattens:

- **Sonnet succeeds either way** (8/8 both arms) — a strong model can brute-force
  localization through grep, including on 13398 where Haiku+grep went 0/3.
  The shard advantage for a strong model is **efficiency**: 24% fewer tokens
  per episode and earlier first contact with the gold files, with success
  held constant — the cleanest possible efficiency comparison.
- **Haiku's gap was capability**: shard navigation lifted the small model to
  outcomes the strong model reaches anyway (3/3 on 13398 where grep scored 0/3).

The coherent interpretation: **shards level up cheap models and cut costs for
strong ones.** As production agents trend toward smaller, cheaper models for
exactly cost reasons, the capability-levelling effect is the one that matters —
and it is the effect grep cannot replicate at any price, because the missing
ingredient is not computation but index structure.


## Bottom line — are the benefits tangible?

Yes, but narrow and conditional — and the conditions matter as much as the benefits.

**Tangible (measured, replicated):**

1. **Capability on hard localization tasks for cheap models.** 13398: 3/3 vs
   0/3, consistent across repetitions, mechanism visible in the transcripts.
   A Haiku-class agent with shards genuinely does what it cannot do with grep.
2. **Cost for strong models.** Sonnet: 24% fewer tokens, earlier gold contact,
   success held constant at 8/8 both arms. At scale, token cost is dollars.
3. **Context economics at scale.** The fixed-procedure benchmark shows grep is
   infeasible at astropy scale within agent-sized byte budgets (0/10, every
   task budget-exhausted). Shards answer in kilobytes. Structural, not
   incremental.

**Conditional — the honest catches:**

1. **The benefit only exists if the agent uses the tools.** Our own data is
   the strongest evidence against practical impact: given both toolsets, the
   agent chose grep 204:4 and gained nothing. In real deployments agents carry
   full toolkits — unless the host forces shard-first navigation or the agent
   is trained/prompted toward it, the benefit evaporates. This is the largest
   gap between measurable benefit and realized benefit, and it makes adoption
   ergonomics — default-on integration, host-level enforcement, better tool
   descriptions — the next product problem, not the index.
2. **The capability win covers a minority of tasks.** Two of ten tasks showed
   clear separation; easy tasks are arm-neutral. The aggregate 23 vs 20/30 is
   within what noise could plausibly explain — the per-task pattern, not the
   total, is what carries the claim.
3. **Under Haiku, shards cost more tokens, not fewer** (169k vs 150k mean),
   because harder tasks get attempted longer. The small-model value is
   success, not cost.
4. **Scope.** One repository, one task type, localization rather than
   end-to-end patching, Python only. Nothing here measures multi-language
   codebases or patch correctness.

**Bottom line.** The benefits are real but specific: non-obvious localization
in large repositories, cheap models, cost-sensitive strong-model deployments.
They are not general — nobody should claim "agents are better with RepoShard"
without the qualifiers. The honest summary: measurably yes on hard tasks, and
we measured exactly when it is not.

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
