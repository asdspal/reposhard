"""LLM-agent localization harness (agent-ability experiment).

One real Claude model (Bedrock Converse) localizes SWE-bench bugs under two
navigation toolsets:

  arm "grep"  : grep + read_file          (classic agent navigation)
  arm "shard" : reposhard orient/blast/hidden + read_file

Same model, same system prompt shape, same step cap, same read_file. Every
message, tool call, token count and wall second is recorded per run.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
MODEL_ID = os.environ.get("AGENTBENCH_MODEL", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
MAX_STEPS = 20
MAX_TOKENS = 2048
READ_CAP_LINES = 200
OUT_CAP_BYTES = 8000

SYSTEM = (
    "You are an expert software engineer localizing a bug in the astropy "
    "repository. You are given a GitHub issue. Identify the exact repository "
    "file(s) whose code must be MODIFIED to fix the bug — not test files, unless "
    "the fix itself is in a test file. Use the available tools to navigate the "
    "codebase efficiently, then call submit_files with the repo-relative paths. "
    "Be precise: include every file that needs modification and no file that "
    "does not. You have at most %d tool calls in total. As soon as you are "
    "confident which file(s) must change, call submit_files immediately — "
    "leftover budget has no value. Do not narrate at length; act." % MAX_STEPS
)


def cap_text(text, cap=OUT_CAP_BYTES):
    data = text.encode("utf-8", errors="replace")
    if len(data) <= cap:
        return text
    return data[:cap].decode("utf-8", errors="replace") + "\n[... truncated at %d bytes]" % cap


def safe_path(root, rel):
    """Resolve rel inside root; refuse escapes."""
    root = Path(root).resolve()
    target = (root / rel).resolve()
    if not str(target).startswith(str(root) + os.sep) and target != root:
        raise ValueError("path escapes the repository")
    return target


def tool_read_file(root, args):
    rel = args.get("path", "")
    try:
        target = safe_path(root, rel)
    except ValueError as exc:
        return {"error": str(exc)}
    if not target.is_file():
        return {"error": f"no such file: {rel}"}
    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(1, int(args.get("start_line", 1)))
    end = int(args.get("end_line", start + READ_CAP_LINES - 1))
    end = min(end, start + READ_CAP_LINES - 1, len(lines))
    body = "\n".join(f"{i + 1}: {lines[i]}" for i in range(start - 1, end))
    return {"path": rel, "total_lines": len(lines),
            "shown": [start, end], "content": cap_text(body)}


def tool_grep(root, args):
    pattern = args.get("pattern", "")
    subdir = args.get("subdir", "")
    try:
        base = safe_path(root, subdir) if subdir else Path(root)
    except ValueError as exc:
        return {"error": str(exc)}
    cmd = ["grep", "-rnE", "--include=*.py", "-m", "200", pattern, str(base)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    lines = proc.stdout.splitlines()
    root_str = str(Path(root).resolve()) + os.sep
    lines = [l.removeprefix(root_str) for l in lines]
    return {"matches": len(lines), "lines": cap_text("\n".join(lines))}


def make_shard_tools(gens_dir):
    from reposhard.tools.blast import reposhard_blast_radius
    from reposhard.tools.hidden import reposhard_hidden_coupling
    from reposhard.tools.orient import reposhard_orient

    def orient(args):
        return reposhard_orient(str(gens_dir), args.get("query", ""), int(args.get("k", 10)))

    def blast(args):
        return reposhard_blast_radius(str(gens_dir), args.get("symbol_id", ""),
                                      int(args.get("depth", 1)))

    def hidden(args):
        return reposhard_hidden_coupling(str(gens_dir), args.get("file_path", "") or None)

    return {"reposhard_orient": orient, "reposhard_blast_radius": blast,
            "reposhard_hidden_coupling": hidden}


def grep_tool_specs():
    return [
        {"toolSpec": {
            "name": "grep",
            "description": "Search Python sources in the repository with a regex "
                           "(grep -rnE). Returns matching lines as path:line:content.",
            "inputSchema": {"json": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "extended regex"},
                    "subdir": {"type": "string", "description": "optional repo-relative subdirectory"},
                },
                "required": ["pattern"]}}}},
        {"toolSpec": {
            "name": "read_file",
            "description": "Read lines of a repository file (numbered, at most 200 lines).",
            "inputSchema": {"json": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start_line": {"type": "integer"},
                    "end_line": {"type": "integer"},
                },
                "required": ["path"]}}}},
    ]


def shard_tool_specs():
    return [
        {"toolSpec": {
            "name": "reposhard_orient",
            "description": "First lookup over the repository's precomputed code shards: "
                           "ranks PublicAPI symbols and modules matching a natural-language "
                           "or identifier query. Each row carries row_id, name, path, "
                           "signature and api_kind.",
            "inputSchema": {"json": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "k": {"type": "integer"},
                },
                "required": ["query"]}}}},
        {"toolSpec": {
            "name": "reposhard_blast_radius",
            "description": "Impact neighborhood of one symbol (by row_id from orient): "
                           "its callers, importers and tests out to a depth, with file "
                           "and line for each.",
            "inputSchema": {"json": {
                "type": "object",
                "properties": {
                    "symbol_id": {"type": "string"},
                    "depth": {"type": "integer"},
                },
                "required": ["symbol_id"]}}}},
        {"toolSpec": {
            "name": "reposhard_hidden_coupling",
            "description": "Hidden dependency pairs: file pairs that co-change in git "
                           "history without importing each other. Pass a repo-relative "
                           "file path to focus, or omit for the top pairs.",
            "inputSchema": {"json": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                }}}}},
        {"toolSpec": {
            "name": "read_file",
            "description": "Read lines of a repository file (numbered, at most 200 lines).",
            "inputSchema": {"json": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start_line": {"type": "integer"},
                    "end_line": {"type": "integer"},
                },
                "required": ["path"]}}}},
    ]


def submit_spec():
    return {"toolSpec": {
        "name": "submit_files",
        "description": "Submit the final answer: the repo-relative paths of the files "
                       "whose code must be modified to fix the bug.",
        "inputSchema": {"json": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}},
                "rationale": {"type": "string"},
            },
            "required": ["paths"]}}}}


def run_agent(arm, issue_text, worktree, gens_dir=None, max_steps=MAX_STEPS):
    """Run one localization episode. Returns the full run record."""
    client = boto3.client("bedrock-runtime", region_name=REGION)
    worktree = str(worktree)
    if arm == "grep":
        specs = grep_tool_specs()
        impls = {"grep": lambda a: tool_grep(worktree, a),
                 "read_file": lambda a: tool_read_file(worktree, a)}
    elif arm == "shard":
        specs = shard_tool_specs()
        impls = make_shard_tools(gens_dir)
        impls["read_file"] = lambda a: tool_read_file(worktree, a)
    elif arm == "both":
        specs = grep_tool_specs()[:1] + shard_tool_specs()
        impls = make_shard_tools(gens_dir)
        impls["grep"] = lambda a: tool_grep(worktree, a)
        impls["read_file"] = lambda a: tool_read_file(worktree, a)
    else:
        raise ValueError(arm)
    specs = specs + [submit_spec()]

    messages = [{"role": "user", "content": [{"text":
        "Here is the GitHub issue:\n\n" + issue_text +
        "\n\nLocalize the bug and call submit_files."}]}]
    transcript = []
    usage = {"inputTokens": 0, "outputTokens": 0}
    submitted = None
    stop_reason = "max_steps"
    t0 = time.perf_counter()
    steps = 0

    while steps < max_steps:
        for attempt in range(6):
            try:
                response = client.converse(
                    modelId=MODEL_ID,
                    system=[{"text": SYSTEM}],
                    messages=messages,
                    toolConfig={"tools": specs},
                    inferenceConfig={"maxTokens": MAX_TOKENS, "temperature": 0.3},
                )
                break
            except client.exceptions.ThrottlingException:
                time.sleep(min(2 ** attempt * 5, 60))
                continue
        else:
            raise RuntimeError("throttled beyond retries")
        usage["inputTokens"] += response["usage"]["inputTokens"]
        usage["outputTokens"] += response["usage"]["outputTokens"]
        out = response["output"]["message"]
        messages.append(out)
        tool_uses = [b for b in out.get("content", []) if "toolUse" in b]
        transcript.append({"role": "assistant",
                           "text": "".join(b.get("text", "") for b in out.get("content", []) if "text" in b),
                           "tool_calls": [{"name": b["toolUse"]["name"],
                                           "input": b["toolUse"]["input"]} for b in tool_uses]})
        if not tool_uses:
            stop_reason = "no_tool_use"
            break
        results = []
        for block in tool_uses:
            steps += 1
            tu = block["toolUse"]
            name = tu["name"]
            args = tu.get("input", {})
            if name == "submit_files":
                submitted = {"paths": args.get("paths", []),
                             "rationale": args.get("rationale", "")}
                results.append({"toolUseId": tu["toolUseId"],
                                "content": [{"json": {"ok": True}}]})
                continue
            try:
                payload = impls[name](args)
            except Exception as exc:  # tool errors are data for the agent
                payload = {"error": f"{type(exc).__name__}: {exc}"}
            text = cap_text(json.dumps(payload, default=str))
            results.append({"toolUseId": tu["toolUseId"], "content": [{"text": text}]})
            transcript.append({"role": "tool", "name": name,
                               "result_bytes": len(json.dumps(payload, default=str))})
        messages.append({"role": "user", "content": [{"toolResult": r} for r in results]})
        if submitted is not None:
            stop_reason = "submitted"
            break

    return {
        "arm": arm,
        "model": MODEL_ID,
        "submitted": submitted,
        "stop_reason": stop_reason,
        "steps": steps,
        "wall_seconds": round(time.perf_counter() - t0, 2),
        "usage": usage,
        "transcript": transcript,
    }
