"""symbol_id grammar (blueprint 7.3, OD-001).

py:<relative_path>:<qualified_name>:<kind>:<signature_hash_8>
The hash input is the qualified name plus the parser's argument text for
functions and methods, or the qualified name alone for classes. Definitions
in one file with the same base id receive #2, #3 in source order.
"""

import hashlib


def hash8(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def symbol_id(relpath, qualname, kind, hash_input):
    base = f"py:{relpath}:{qualname}:{kind}:{hash8(hash_input)}"
    return base


def assign_ids(relpath, rows):
    """Assign symbol ids to pyparse rows, suffixing duplicates in source order."""
    seen = {}
    out = []
    for row in rows:
        if row["kind"] == "class":
            hash_input = row["qualname"]
        else:
            hash_input = f"{row['qualname']}({row['args']})"
        base = symbol_id(relpath, row["qualname"], row["kind"], hash_input)
        seen[base] = seen.get(base, 0) + 1
        row = dict(row)
        row["id"] = base if seen[base] == 1 else f"{base}#{seen[base]}"
        out.append(row)
    return out
