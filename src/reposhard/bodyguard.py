"""The no-body guard (blueprint 9.4, OD-002 item 7, T-017).

Every string the writers store is a declaration header, a summary line, a
path, or an import statement - never a body segment. assert_no_body rejects
None, multi-line strings, and body markers; permitted_declaration returns the
exact header text of a def or class node.
"""

import ast
import re

BODY_MARKER = re.compile(r"\b(return|yield|raise|await)\s")


def permitted_declaration(node):
    """The exact header text of one FunctionDef/AsyncFunctionDef/ClassDef.

    None from the source segment is a failure (OD-014 item 3 edge case).
    """
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        from reposhard.pyparse import _arg_text

        return f"def {node.name}({_arg_text(node.args)})"
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in node.bases)
        return f"class {node.name}({bases})" if bases else f"class {node.name}"
    raise ValueError(f"not a declaration node: {type(node).__name__}")


def check_string(value):
    """Raise ValueError when one string holds a body segment or marker."""
    if value is None:
        raise ValueError("None is not a permitted stored string")
    if not isinstance(value, str):
        raise TypeError(f"non-string value {type(value).__name__}")
    if "\n" in value or "\r" in value:
        raise ValueError(f"multi-line string rejected: {value[:40]!r}")
    if BODY_MARKER.search(value):
        raise ValueError(f"body marker in string: {value[:60]!r}")


def assert_no_body(rows):
    """Reject any string holding a body segment or a body marker."""
    for value in rows:
        check_string(value)
