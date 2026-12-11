"""Parser limits (blueprint 14.2, OD-002 item 6, OD-004 item 1).

One skip reason per file. Size above 2 MiB, AST nesting above 100, non-Python
source by extension, non-source files, syntax errors and non-UTF-8 bytes.
"""

import ast

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_AST_NESTING = 100

SOURCE_EXTENSIONS = {
    ".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".rb", ".c", ".cc", ".cpp",
    ".h", ".hpp", ".rs", ".cs", ".swift", ".kt", ".php", ".lua", ".sh",
}


def ast_depth(tree):
    """Longest root-to-leaf path in node count, computed iteratively (S-18)."""
    best = 0
    stack = [(tree, 1)]
    while stack:
        node, d = stack.pop()
        best = max(best, d)
        for child in ast.iter_child_nodes(node):
            stack.append((child, d + 1))
    return best


def source_with_depth(target_depth):
    """Nested list literal whose measured AST depth is exactly target_depth (S-18)."""
    for k in range(1, 400):
        src = "x = " + "[" * k + "]" * k + "\n"
        if ast_depth(ast.parse(src)) == target_depth:
            return src
    raise RuntimeError(f"no nesting produces depth {target_depth}")


def classify_path(relpath, size, depth):
    """The one skip reason for a file, or None when the file may be indexed.

    depth is the measured AST depth for parsed Python files and None otherwise.
    """
    dot = relpath.rfind(".")
    ext = relpath[dot:].lower() if dot >= 0 else ""
    if ext != ".py":
        if ext in SOURCE_EXTENSIONS:
            return "unsupported_language"
        return "non_source"
    if size > MAX_FILE_BYTES:
        return "file_too_large"
    if depth is not None and depth > MAX_AST_NESTING:
        return "too_deep"
    return None


def extension_of(relpath):
    dot = relpath.rfind(".")
    return relpath[dot:].lower() if dot >= 0 else ""
