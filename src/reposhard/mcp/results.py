"""Tool result mapping (2_system_design srd 4.7, D-035).

One envelope maps to exactly one result object: content is the same JSON
as structuredContent, serialized once so the two cannot drift; isError is
true exactly for error envelopes.
"""
import json


def tool_result(envelope):
    text = json.dumps(envelope, separators=(",", ":"))
    return {
        "content": [{"type": "text", "text": text}],
        "structuredContent": json.loads(text),
        "isError": not envelope.get("ok", False),
    }
