# Agent-ability evaluation — method

Question: does adding RepoShard navigation tools measurably improve a real
coding agent's ability to localize bugs, compared with classic grep+read
navigation?

## Design

- **Tasks**: the same frozen 10-task SWE-bench-verified astropy selection as
  the fixed-procedure benchmark (`bench/tasks.csv`), each pinned to its base
  commit, gold target files derived from the SWE-bench patch field
  (`bench/oracle/<task>.json`, independent of any tool output).
- **Agent**: one real LLM — Claude Haiku 4.5 via AWS Bedrock Converse
  (`us.anthropic.claude-haiku-4-5-20251001-v1:0`), temperature 0.3,
  maxTokens 2048 per turn, at most 20 tool calls per episode.
- **Arms** (same model, same system prompt, same step cap):
  - `grep` — `grep` (regex search over the Python sources) + `read_file`
  - `shard` — `reposhard_orient` + `reposhard_blast_radius` +
    `reposhard_hidden_coupling` + `read_file` (shard navigation *replacing* grep)
  - `both` — grep + read_file + the three shard tools (the product claim:
    shards *added to* a classic agent toolkit)
- **Repetitions**: 3 independent episodes per cell (90 episodes total) —
  single-run noise on these tasks is large.
- **Measurements per episode**: hit (any gold file in the submission),
  recall/precision, input+output tokens billed by the API, wall seconds,
  steps used, stop reason, full transcript.
- **Fairness controls**: identical `read_file` implementation in all arms;
  identical prompt except the tool list; same per-response output caps
  (8 KB); same step budget. The shards used by the shard/both arms are the
  same frozen generations the fixed-procedure benchmark used — indexing cost
  is *not* charged to episode time and is reported separately (the index is
  built once per repository state and amortized across all future tasks).

## Honest limitations

- Localization is the first half of bug fixing, not the whole task: we do not
  measure patch correctness (no per-commit astropy build/test farm).
- One model, one temperature, one prompt — results do not automatically
  transfer to other models; the arm comparison is what is controlled.
- Episodes are single-shot: no iterative repair after a wrong submission.
- 3 repetitions bound but do not eliminate noise; per-cell hit rates are
  reported as x/3, not percentages.

## Reproduction

```
pip install boto3   # plus AWS credentials with Bedrock Claude access
git clone --bare https://github.com/astropy/astropy /tmp/agentbench/astropy.git
python bench/agentbench/run_agent_eval.py --arms grep,shard,both --reps 3 --jobs 6
python bench/agentbench/analyze2.py bench/agentbench/results-final
```

Episodes cost roughly USD 0.02–0.15 each in Bedrock tokens (measured totals
in the results files).
