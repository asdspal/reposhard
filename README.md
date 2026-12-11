# RepoShard

One git repository becomes three Relate single-file graph stores — skeleton, dependencies, and co-change evolution — that coding agents query through MCP.

## Use case

A coding agent drops into an unfamiliar repository and needs connected context, fast: what does this module expose, what breaks if I change this function, and which files always change together. RepoShard indexes the repository once and answers those three questions over MCP (stdio or streamable HTTP on 127.0.0.1) with small, bounded JSON responses — no database server, no cloud account, no keys.

## Measured evidence

Two controlled evaluations, both reproducible from this repository:

**Real coding agents (bench/agentbench/).** One real LLM (Claude Haiku 4.5 via Bedrock) localized real SWE-bench-verified astropy bugs — 10 frozen tasks, 3 repetitions per cell, 90 episodes, USD 14.60 total cost. Same model, same prompt, same step budget; only the navigation tools differed:

| navigation toolset | gold-file hits |
|---|---|
| grep + read_file | 20/30 |
| **RepoShard tools + read_file** | **23/30** |
| both toolsets available | 20/30 |

The separation is the hard tasks, not the easy ones. On astropy 13398 (4 gold files, location not derivable from the issue text): shard navigation **3/3**, grep **0/3** — complete separation. And a measurable behavioural catch: given both toolsets, the agent chose grep 204 times and orient 4 times, performing exactly like grep-only — the capability pays off only when the agent actually orients. Replication with Claude Sonnet 4.6 (16 episodes on the diagnostic subset): both toolsets succeed 8/8, but shard navigation costs 24% fewer tokens with earlier gold-file contact — shards level up cheap models and cut costs for strong ones. Full transcripts, method, and per-task tables: [bench/agentbench/REPORT.md](bench/agentbench/REPORT.md).

**Fixed-procedure benchmark (bench/reports/benchmark.md).** The same 10 tasks with a fixed scripted procedure and byte budgets: the grep baseline is infeasible at astropy scale (0/10, every task budget-exhausted — one import grep returns >64 KiB by itself) while the RepoShard procedure answers in kilobytes.

## What the graph models and its important relationships

RepoShard builds three shards, each a graph of the repository at one pinned commit:

- **skeleton.rl** — `Module` nodes (path, summary, lines of code) and `PublicAPI` nodes (name, kind, signature, symbol_id), connected by **EXPOSES** edges. This is the compressed map an agent orients itself with.
- **deps.rl** — `File`, `Symbol`, and `Test` nodes with the relationships that make change impact computable: **CALLS** (one edge per call site, with line and column), **IMPORTS** (one edge per import statement), **TESTED_BY** (a symbol directly called by a test), and **DEFINED_IN** (a symbol to its file).
- **evolution.rl** — `File` nodes with churn scores and **CO_CHANGED_WITH** edges mined from the git history: how often two files change in the same commit and how strongly they are coupled, with renames followed across history.

## Relate mode: single file, and why

Each shard is a Relate **single-file** store (one `.rl` file per shard), opened through the pinned `relate-db` **1.6.0** Python binding. The single-file mode was chosen over in-memory or directory modes because the shard is the artifact: it can be committed to git, hashed into the generation manifest, copied, and opened read-only without any server process or directory lock. Three small files beat one fragile directory tree for a tool whose outputs must be reproducible byte-for-byte.

## Setup

Prerequisites: **Python 3.9** or newer and **git**. No other services or keys.

## Commands to a first result

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m reposhard serve stdio --out shards
# or index your own repository:
.venv/bin/python -m reposhard index /path/to/repo --out shards
```

The repository ships committed sample shards for `psf/requests` at commit `76dfda3dbbe33933fa68700320ad889a3b97aa6a`, so the `serve` command above answers queries immediately after install. Point any MCP host at the stdio server (or use `serve http --out shards` for streamable HTTP on 127.0.0.1) and call `reposhard_orient`, `reposhard_blast_radius`, or `reposhard_hidden_coupling`.

## Browser shard explorer (zero network)

The same shards open visually in a web browser — the pinned Relate WASM build runs the queries locally, offline:

**Try it now without cloning**: the explorer is deployed at
<https://reposhard.vercel.app> — click **skeleton**, **deps** or **evolution**
on the landing page and the sample shard renders immediately as an interactive
graph (the sample files are the committed ones:
[skeleton.rl](shards/web/skeleton.rl) — module/API structure,
[deps.rl](shards/web/deps.rl) — calls/imports/tests,
[evolution.rl](shards/web/evolution.rl) — co-change coupling).
Or serve the copy in this repository yourself:

```sh
cd viewer/web
python3 -m http.server 8377
# open http://127.0.0.1:8377/ in a browser, click "Choose File" and pick
# shards/web/skeleton.rl (module/API structure), deps.rl (calls/imports/tests),
# or evolution.rl (co-change coupling) from this repository
```

The explorer renders the shard as an interactive force-directed constellation — drag to pan, scroll to zoom, click any node for its full properties and neighbor edges (click a neighbor to jump to it), filter node types from the sidebar, or search to highlight files and symbols by name. No server-side component: after the page assets load, the shard never leaves the machine (the browser proof, T-024, asserts zero network requests after the file is set — extended in M7.9 to assert the rendered graph itself equals the committed shard, node for node, edge for edge).

## Persistent store path

`shards/` in this repository is the persistent store: `shards/current` points at the active generation under `shards/generations/gen-*/`, which holds `skeleton.rl`, `deps.rl`, `evolution.rl`, and `manifest.json` with per-shard SHA-256 hashes. Every tool response carries the shard name, hash, and generation it was answered from.

## Honest limits

- **Python only.** Multi-language parsing is out of scope: only `.py` files are parsed; everything else is recorded as non-source in the index summary.
- **Resolution is static and deliberately shallow**: only direct name, attribute, `self`/`cls`, and simple constructor-assignment calls resolve; dynamic dispatch, decorators, and metaprogramming produce unresolved rows, not guesses.
- **Test coverage edges only see pytest-style tests**: a `Test` node is a top-level function starting with `test_` in a `test_*.py`/`*_test.py` file. Class-based test methods create no TESTED_BY edges, and absolute imports of a package that uses a `src/` layout do not resolve to repository module paths — on the committed sample shards most test-to-library edges are absent for exactly this reason.
- **History heuristics**: commits touching more than 50 files and merge commits are excluded from churn and co-change; rename following depends on git's similarity detection.
- Responses are capped at 100 rows (blast), 50 rows (hidden coupling), 20 rows (orient), and 16384 bytes; truncation is always flagged, never silent.
