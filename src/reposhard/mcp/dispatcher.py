"""JSON-RPC dispatcher shared by both transports (blueprint 14.3).

One dispatch(line) entry point: parse, validate, route, answer. Both the
stdio and the streamable HTTP transport call it, so the protocol table has
exactly one implementation (OD-004 item 2).

Length caps are argument level (OD-005 item 4): a valid tools/call whose
query is over 4096 characters or whose symbol_id or file_path is over 1024
characters keeps its request id and answers -32602 with data
{reason: argument_too_long, field, limit}. No tool runs.
"""
import json

PROTOCOL_VERSION = "2025-06-18"
SERVER_VERSION = "0.1.0"
RELATE_DB_PIN = "1.6.0"

QUERY_LIMIT = 4096
ID_LIMIT = 1024

TOOLS = [
    {
        "name": "reposhard_orient",
        "description": "Rank the modules and public API rows of the indexed "
                       "repository against a free-text query.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "free-text query, up to 4096 characters"},
                "k": {"type": "integer", "description": "row count, 1 to 20", "default": 5},
            },
            "required": ["query"],
        },
    },
    {
        "name": "reposhard_blast_radius",
        "description": "Caller, import and test rows reachable from one symbol.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol_id": {"type": "string", "description": "the 7.3 symbol id grammar"},
                "depth": {"type": "integer", "description": "query depth, 1 to 3", "default": 3},
            },
            "required": ["symbol_id"],
        },
    },
    {
        "name": "reposhard_hidden_coupling",
        "description": "Co-change neighbours of one indexed file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "repository-relative path of an indexed file"},
                "min_weight": {"type": "number", "description": "minimum coupling weight, 0.0 to 1.0", "default": 0.3},
            },
            "required": ["file_path"],
        },
    },
]

TOOL_NAMES = {t["name"] for t in TOOLS}

_SHARDS_DIR = None


def configure(shards_dir):
    """Point the dispatcher at one completed index output directory."""
    global _SHARDS_DIR
    _SHARDS_DIR = shards_dir


def _error(frame_id, code, message, data=None):
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": frame_id, "error": err}


def _is_request(msg):
    return (isinstance(msg, dict)
            and msg.get("jsonrpc") == "2.0"
            and isinstance(msg.get("method"), str))


def _argument_too_long(frame_id, field, limit):
    return _error(frame_id, -32602, "Invalid params",
                  {"reason": "argument_too_long", "field": field, "limit": limit})


def _call_tool(name, arguments):
    from reposhard.tools.blast import reposhard_blast_radius
    from reposhard.tools.hidden import reposhard_hidden_coupling
    from reposhard.tools.orient import reposhard_orient

    if name == "reposhard_orient":
        return reposhard_orient(_SHARDS_DIR, arguments.get("query"),
                                arguments.get("k", 5))
    if name == "reposhard_blast_radius":
        return reposhard_blast_radius(_SHARDS_DIR, arguments.get("symbol_id"),
                                      arguments.get("depth", 3))
    return reposhard_hidden_coupling(_SHARDS_DIR, arguments.get("file_path"),
                                     arguments.get("min_weight", 0.3))


def _tools_call(frame_id, params):
    if not isinstance(params, dict) or "name" not in params:
        return _error(frame_id, -32602, "Invalid params")
    name = params["name"]
    if name not in TOOL_NAMES:
        return _error(frame_id, -32602, "Invalid params",
                      {"reason": "unknown_tool", "tool": str(name)[:100]})
    arguments = params.get("arguments") or {}
    if not isinstance(arguments, dict):
        return _error(frame_id, -32602, "Invalid params")
    from reposhard.args import ArgumentTooLong, InvalidParams
    try:
        envelope = _call_tool(name, arguments)
    except ArgumentTooLong as exc:
        # argument level (OD-005 item 4): the request id is kept (9.5)
        return _argument_too_long(frame_id, exc.field, exc.limit)
    except InvalidParams:
        # wrong types are protocol-level -32602 (OD-006 Q-103)
        return _error(frame_id, -32602, "Invalid params")
    result = {
        "content": [{"type": "text", "text": json.dumps(envelope, separators=(",", ":"))}],
        "structuredContent": envelope,
        "isError": not envelope.get("ok", False),
    }
    return {"jsonrpc": "2.0", "id": frame_id, "result": result}


def dispatch(line):
    """Answer one JSON-RPC line; None for a notification."""
    try:
        msg = json.loads(line)
    except ValueError:
        return _error(None, -32700, "Parse error")
    if not _is_request(msg):
        return _error(None, -32600, "Invalid Request")
    if "id" not in msg:
        return None  # a notification is never answered
    frame_id = msg["id"]
    method = msg["method"]
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": frame_id, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "serverInfo": {"name": "reposhard", "version": SERVER_VERSION,
                           "relateDb": RELATE_DB_PIN},
            "capabilities": {"tools": {}},
        }}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": frame_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        return _tools_call(frame_id, msg.get("params"))
    if method.startswith("notifications/"):
        return None
    return _error(frame_id, -32601, "Method not found")
