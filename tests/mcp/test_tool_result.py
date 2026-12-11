"""M4.3/D-035: envelope -> {content, structuredContent, isError} mapping.
content and structuredContent carry the same JSON and cannot drift."""
import json

from reposhard.mcp.results import tool_result

SUCCESS = {"ok": True, "truncated": False, "count": 1,
           "rows": [{"row_id": "x", "score": 3}],
           "shard": {"name": "skeleton.rl", "sha256": "ab" * 32, "generation": "gen-x-1"}}
ERROR = {"ok": False, "truncated": False,
         "error": {"code": "bad_k", "fix": "use k from 1 to 20", "candidates": []},
         "shard": {"name": None, "sha256": None, "generation": None}}


def test_success_maps_to_is_error_false():
    result = tool_result(SUCCESS)
    assert result["isError"] is False


def test_error_maps_to_is_error_true():
    result = tool_result(ERROR)
    assert result["isError"] is True


def test_content_equals_structured_content():
    for envelope in (SUCCESS, ERROR):
        result = tool_result(envelope)
        assert len(result["content"]) == 1
        block = result["content"][0]
        assert block["type"] == "text"
        # the two carry the same JSON and cannot drift apart
        assert json.loads(block["text"]) == result["structuredContent"]
        assert json.loads(block["text"]) == envelope
