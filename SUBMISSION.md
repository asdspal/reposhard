# RepoShard submission checklist

Public clone URL: https://github.com/asdspal/reposhard.git (same value as repo.json).

Every row names its evidence. Rows that cannot be checked by a machine are
marked MANUAL and were verified by the operator; the topic and visibility
check cannot run offline, so the test suite covers this file and the GitHub
page check is manual.

| # | Item | Evidence | State |
|---|---|---|---|
| 1 | Start date stated in the submission text, on or after 2026-11-11 | The submission text states: work on RepoShard started on 2026-12-11 | ticked when the submission text carries the sentence |
| 2 | First commit evidence | `git log --reverse --format=%H %cI` first line: `a41f40395d8e975d0fb210b60901d38225e65e3b 2026-12-11T12:41:51+05:30` — on or after 2026-11-11 | DONE 2026-12-11 |
| 3 | Reused earlier code disclosed | No earlier code was reused; the project was written fresh in this repository within the challenge window | DONE |
| 4 | Significant AI coding tool use described | Submission text paragraph: RepoShard was built with AI coding tools (Kiro for the contest pipeline; Cognition Devin executing the milestone plan), used for planning, implementation, tests, and evidence recording | ticked in the submission text |
| 5 | Third-party tools and Relate capabilities listed | relate-db 1.6.0 (single-file stores, EXPLAIN plan reads, the statement deadline), Cypher as the query language, the MCP stdio and streamable HTTP transports, tiktoken for benchmark counts, git for history mining | DONE — listed here |
| 6 | Public GitHub repository with topic relate | MANUAL: repository page check of the topic list showing `relate` and public visibility, recorded in plan/evidence/M5.4.txt | manual check |
| 7 | Open-source license file at the repository root | LICENSE at the root, MIT | DONE 2026-12-11 |
| 8 | README sections complete | pitch, use case, relationships, Relate mode and why, prerequisites, commands to a first result, store paths, honest limits | DONE in M5.3 |
| 9 | Committed sample shards and manifest for the pinned commit | shards/ generation manifest, source_commit 76dfda3dbbe33933fa68700320ad889a3b97aa6a | DONE in M5.1 |
| 10 | Cold clone reaches a first query result from the README alone | transcript in plan/evidence/M5.6.txt — COLD_CLONE_PASS | DONE in M5.6 |
| 11 | Demo video of 1 to 2 minutes | demo/reposhard-demo.mp4 committed in this repository (62 s): indexing plus orient, blast_radius and hidden_coupling calls with real output; link: https://github.com/asdspal/reposhard/blob/main/demo/reposhard-demo.mp4 | DONE in M5.8 |
| 12 | MCP host run of the three tools over stdio and streamable HTTP | S-4 scripted host transcripts in plan/evidence/M4.10.txt; the real-host record is an operator step | partially done — real host pending |
| 13 | Judges run without a paid key | README states no keys are needed; the cold clone run used no key | DONE in M5.6 |
| 14 | Benchmark and measurement report in docs/ | docs/ report pending M6 | open |
| 15 | Judging rule statement (official weights 30/25/20/15/10) | submission text follows the official rules weights | ticked in the submission text |
| 16 | Paid-key rule check | the core path uses no paid service — stated here and in the README | DONE |
| 17 | Honest limits section in the README | limits list present since M5.3, including the src-layout resolution gap and the class-based test rule | DONE in M5.3 |

## Requirement dispositions (M6/M7 exit gates)

R-018b PASS — real-agent evaluation added 2026-12-11: 90 controlled episodes of one real LLM (Claude Haiku 4.5 via Bedrock) localizing the same 10 frozen tasks under three navigation toolsets — shard-only 23/30 gold-file hits vs grep-only 20/30, with complete separation on the hardest task (astropy 13398: shard 3/3, grep 0/3) and a measured tool-choice-inertia finding (both-toolset arm: 204 grep vs 4 orient calls) — bench/agentbench/REPORT.md, METHOD.md, full transcripts in results-final/ — replicated with Claude Sonnet 4.6 (16 episodes, results-sonnet/): both arms 8/8 but shard navigation 24% fewer tokens and earlier gold contact

R-018 PASS — both benchmark arms ran on all 10 frozen oracle tasks, each row on its own base-commit generation (oracle hash check pass, every generation source_commit equals its base_commit): Arm A 0/10 successes (all 10 budget_exhausted — one grep over astropy already exceeds the 64 KiB byte budget), Arm B 2/10 successes — bench/reports/benchmark.md

R-024 PASS — T-024 in pinned Chrome 149.0.7827.102: shard counts match the manifest (419 nodes, 688 edges), the DEFINED_IN seed query returns exactly one row (src/requests/help.py), zero network requests after the file is set, one open operation under repeated clicks — plan/evidence/M7.4.txt

R-026 PASS — T-026 vector index modes: off by default stores nothing and answers vector_disabled; on returns the hand-computed nearest module ordering with relate's rescaled cosine scores — plan/evidence/M7.6.txt
