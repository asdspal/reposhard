"""JSON-RPC dispatcher shared by both transports (blueprint 14.3).

M4.1 lands the minimal initialize reply the framing tests need; M4.2 adds
the full protocol table. Kept deliberately small here.
"""
import json


def dispatch(line):
    """Answer one JSON-RPC line; None for notifications."""
    try:
        request = json.loads(line)
    except ValueError:
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32700, "message": "Parse error"}}
    if not isinstance(request, dict) or "method" not in request:
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "Invalid Request"}}
    if "id" not in request:
        return None  # notification
    if request["method"] == "initialize":
        return {"jsonrpc": "2.0", "id": request["id"], "result": {
            "protocolVersion": "2025-06-18",
            "serverInfo": {"name": "reposhard", "version": "0.1.0"},
            "capabilities": {"tools": {}},
        }}
    return {"jsonrpc": "2.0", "id": request["id"],
            "error": {"code": -32601, "message": "Method not found"}}
