"""Response bounds (blueprint 9.5, OD-001; error budget of OD-002 item 5).

Field cuts are absolute: signature at 240 characters, summary at 160, fix
text at 300, candidates at 5 - every cut sets truncated true. Byte budgets
are measured on the UTF-8 encoding of the JSON body: success responses drop
trailing rows until they fit 16384 bytes; error responses cut the fix text
first, then drop candidates, until they fit 2048 bytes. Paths are never cut.
"""

import json

SIGNATURE_CAP = 240
SUMMARY_CAP = 160
FIX_CAP = 300
CANDIDATES_CAP = 5
SUCCESS_BYTES = 16384
ERROR_BYTES = 2048


def serialize(obj):
    """The one wire form of every envelope: compact separators, UTF-8. The
    byte budgets of 9.5 are measured on exactly these bytes."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def encoded_bytes(obj):
    return len(serialize(obj))


def cut_field(text, cap):
    """Cut to cap-3 characters plus '...' when over cap characters."""
    if not isinstance(text, str) or len(text) <= cap:
        return text, False
    return text[: cap - 3] + "...", True


def _fit_row_fields(row):
    cut = False
    if "signature" in row:
        row["signature"], did = cut_field(row["signature"], SIGNATURE_CAP)
        cut = cut or did
    if "summary" in row:
        row["summary"], did = cut_field(row["summary"], SUMMARY_CAP)
        cut = cut or did
    # paths are never cut (9.5)
    return cut


def fit_success(env):
    rows = list(env["rows"])
    truncated = bool(env["truncated"])
    for row in rows:
        if isinstance(row, dict):
            truncated = _fit_row_fields(row) or truncated
    while rows and encoded_bytes({**env, "rows": rows}) > SUCCESS_BYTES:
        rows = rows[:-1]
        truncated = True
    env["rows"] = rows
    env["count"] = len(rows)
    env["truncated"] = truncated
    return env


def fit_error(env):
    err = env["error"]
    truncated = False
    err["fix"], did = cut_field(err["fix"], FIX_CAP)
    truncated = truncated or did
    cands = list(err["candidates"])
    if len(cands) > CANDIDATES_CAP:
        cands = cands[:CANDIDATES_CAP]
        truncated = True
    err["candidates"] = cands
    while err["candidates"] and encoded_bytes(env) > ERROR_BYTES:
        err["candidates"] = err["candidates"][:-1]
        truncated = True
    while encoded_bytes(env) > ERROR_BYTES and len(err["fix"]) > 3:
        err["fix"] = err["fix"][: max(3, len(err["fix"]) - 100)]
        if not err["fix"].endswith("..."):
            err["fix"] = err["fix"][:-3] + "..." if len(err["fix"]) > 3 else err["fix"]
        truncated = True
    env["truncated"] = truncated
    return env
