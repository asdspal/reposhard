"""Python AST extraction helpers (M2.2).

public_symbols(tree): top-level public functions and classes and the public
methods of those classes (A-303: public means no leading underscore), with
positions and the declaration text with no body (OD-015 item 4).
"""

import ast


def _arg_text(arguments):
    parts = []
    pos = list(arguments.posonlyargs) + list(arguments.args)
    defaults = [None] * (len(pos) - len(arguments.defaults)) + list(arguments.defaults)
    for arg, default in zip(pos, defaults):
        text = arg.arg
        if arg.annotation is not None:
            text += ": " + ast.unparse(arg.annotation)
        if default is not None:
            text += "=" + ast.unparse(default)
        parts.append(text)
    if arguments.posonlyargs:
        parts.insert(len(arguments.posonlyargs), "/")
    if arguments.vararg is not None:
        parts.append("*" + arguments.vararg.arg)
    elif arguments.kwonlyargs:
        parts.append("*")
    for arg, default in zip(arguments.kwonlyargs, arguments.kw_defaults):
        text = arg.arg
        if arg.annotation is not None:
            text += ": " + ast.unparse(arg.annotation)
        if default is not None:
            text += "=" + ast.unparse(default)
        parts.append(text)
    if arguments.kwarg is not None:
        parts.append("**" + arguments.kwarg.arg)
    return ", ".join(parts)


def _def_row(node, qualname, kind):
    args = _arg_text(node.args)
    return {
        "name": qualname,
        "qualname": qualname,
        "kind": kind,
        "args": args,
        "signature": f"def {node.name}({args})",
        "start_line": node.lineno,
        "start_column": node.col_offset,
        "end_line": node.end_lineno,
    }


def _class_row(node, qualname):
    bases = ", ".join(ast.unparse(b) for b in node.bases)
    signature = f"class {node.name}({bases})" if bases else f"class {node.name}"
    return {
        "name": qualname,
        "qualname": qualname,
        "kind": "class",
        "args": "",
        "signature": signature,
        "start_line": node.lineno,
        "start_column": node.col_offset,
        "end_line": node.end_lineno,
    }


def public_symbols(tree):
    """Public top-level symbols of one module, in source order."""
    rows = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            rows.append(_def_row(node, node.name, "function"))
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            rows.append(_class_row(node, node.name))
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and not sub.name.startswith("_"):
                    rows.append(_def_row(sub, f"{node.name}.{sub.name}", "method"))
    rows.sort(key=lambda r: (r["start_line"], r["start_column"]))
    return rows


def production_symbols(tree):
    """All top-level functions, classes and their methods (blueprint 7.0a).

    Unlike public_symbols this includes underscore names: deps.rl Symbols are
    production symbols regardless of visibility.
    """
    rows = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            rows.append(_def_row(node, node.name, "function"))
        elif isinstance(node, ast.ClassDef):
            rows.append(_class_row(node, node.name))
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    rows.append(_def_row(sub, f"{node.name}.{sub.name}", "method"))
    rows.sort(key=lambda r: (r["start_line"], r["start_column"]))
    return rows
