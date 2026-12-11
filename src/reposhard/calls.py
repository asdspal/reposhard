"""Call resolution and classification (blueprint 7.0a, OD-004 item 4, spike S-19).

Every call site gets exactly one class from its lexical context. Resolution
forms: Name calls through rules 1-2, alias.name through rule 3, self/cls
methods, and var.name() for simple constructor assignments. Every other form
is unresolved; attribute chains beyond one level are qualified_call_unsupported.
"""

import ast
import os

from reposhard.deps import extract_tests, is_test_file
from reposhard.names import bind_from_import


def classify_file_calls(relpath, tree):
    """(line, col) -> class for every ast.Call in one file (spike S-19 part B)."""
    test = is_test_file(relpath)
    out = {}

    def inner_ctx(ctx, name):
        if ctx == ("module",):
            return ("func", name)
        if ctx[0] == "class":
            return ("method", ctx[1], name)
        return ctx

    def classify(ctx):
        if test:
            if ctx == ("module",):
                return "module_level_call"
            if ctx[0] == "func" and ctx[1].startswith("test_"):
                return "resolve_test"
            return "non_test_context"
        if ctx[0] in ("func", "method"):
            return "resolve_production"
        return "non_production_caller"

    def walk(node, ctx):
        if isinstance(node, ast.Call):
            out[(node.lineno, node.col_offset)] = classify(ctx)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                walk(dec, ctx)
            inner = inner_ctx(ctx, node.name)
            for stmt in node.body:
                walk(stmt, inner)
            return
        if isinstance(node, ast.ClassDef):
            for dec in node.decorator_list:
                walk(dec, ctx)
            inner = ("class", node.name) if ctx == ("module",) else ctx
            for stmt in node.body:
                walk(stmt, inner)
            return
        for child in ast.iter_child_nodes(node):
            walk(child, ctx)

    for stmt in tree.body:
        walk(stmt, ("module",))
    return out


def build_import_bindings(relpath, tree, index):
    """alias name -> binding for every import statement of one file."""
    bindings = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    target = index.module_file(alias.name)
                    if target:
                        bindings[alias.asname] = ("module", target, alias.name)
                else:
                    top = alias.name.split(".")[0]
                    target = index.module_file(top)
                    if target:
                        bindings[top] = ("module", target, top)
        elif isinstance(node, ast.ImportFrom):
            module = index.resolve_module(relpath, node.module, node.level)
            if not module:
                continue
            for alias in node.names:
                bound = alias.asname or alias.name
                status, detail = bind_from_import(index, module, alias.name)
                if status == "submodule":
                    bindings[bound] = ("module", detail, module + "." + alias.name)
                elif status == "definition":
                    bindings[bound] = ("definition", detail, alias.name)
                elif status == "ambiguous_import" and detail and ":" in str(detail[0]):
                    pairs = [tuple(c.rsplit(":", 1)) for c in detail]
                    bindings[bound] = ("ambiguous_def", [(f, int(n)) for f, n in pairs], alias.name)
    return bindings


def _top_level(symbols):
    """simple name -> rows for the top-level functions and classes of one file."""
    out = {}
    for row in symbols:
        if "." not in row["qualname"]:
            out.setdefault(row["qualname"].split(".")[-1], []).append(row)
    return out


def _methods(symbols, cls):
    return {r["qualname"].split(".")[-1]: r for r in symbols
            if r["qualname"].startswith(cls + ".")}


def resolve_repo_calls(repo, files, index, symbols_by_file):
    """Resolve and classify every call site of the listed files."""
    calls = []
    tested_by = []
    tested_by_pairs = set()
    unresolved = []
    class_counts = {}
    for rel in files:
        result = _resolve_file_calls(repo, rel, index, symbols_by_file)
        calls.extend(result["calls"])
        unresolved.extend(result["unresolved"])
        for row in result["tested_by"]:
            pair = (row["symbol"], row["test"])
            if pair not in tested_by_pairs:
                tested_by_pairs.add(pair)
                tested_by.append(row)
        for cls, count in result["class_counts"].items():
            class_counts[cls] = class_counts.get(cls, 0) + count
    return {"calls": calls, "tested_by": tested_by, "unresolved": unresolved,
            "class_counts": class_counts}


def _resolve_file_calls(repo, rel, index, symbols_by_file):
    full = os.path.join(repo, rel)
    with open(full, errors="replace") as fh:
        source = fh.read()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {"calls": [], "tested_by": [], "unresolved": [], "class_counts": {}}
    classes = classify_file_calls(rel, tree)
    class_counts = {}
    for cls in classes.values():
        class_counts[cls] = class_counts.get(cls, 0) + 1
    bindings = build_import_bindings(rel, tree, index)
    own = symbols_by_file.get(rel, [])
    own_top = _top_level(own)
    test_rows = {t["start_line"]: t["id"] for t in extract_tests(rel, tree)} if is_test_file(rel) else {}
    calls = []
    tested_by = []
    unresolved = []

    def symbol_at(file, name, line=None):
        rows = [r for r in symbols_by_file.get(file, [])
                if "." not in r["qualname"] and r["qualname"].split(".")[-1] == name]
        if line is not None:
            rows = [r for r in rows if r["start_line"] == line]
        return rows

    def resolve_name(name):
        rows = own_top.get(name, [])
        if len(rows) == 1:
            return ("resolved", rows[0]["id"])
        if len(rows) > 1:
            return ("ambiguous_name", [r["id"] for r in rows])
        binding = bindings.get(name)
        if binding is None:
            return ("no_record", None)
        kind, detail, _ = binding
        if kind == "definition":
            file, line = detail
            rows = symbol_at(file, binding[2], line)
            if len(rows) == 1:
                return ("resolved", rows[0]["id"])
            if len(rows) > 1:
                return ("ambiguous_name", [r["id"] for r in rows])
            return ("no_record", None)
        if kind == "ambiguous_def":
            candidates = []
            for file, line in detail:
                candidates.extend(r["id"] for r in symbol_at(file, binding[2], line))
            return ("ambiguous_name", candidates)
        return ("no_record", None)

    def resolve_attr(alias, name):
        binding = bindings.get(alias)
        if binding is not None and binding[0] == "module":
            rows = symbol_at(binding[1], name)
            if len(rows) == 1:
                return ("resolved", rows[0]["id"])
            if len(rows) > 1:
                return ("ambiguous_name", [r["id"] for r in rows])
            return ("no_record", None)
        return ("qualified_call_unsupported", None)

    def resolve_constructor(call_node):
        func = call_node.func
        if isinstance(func, ast.Name):
            res = resolve_name(func.id)
            return res[1] if res[0] == "resolved" else None
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            res = resolve_attr(func.value.id, func.attr)
            return res[1] if res[0] == "resolved" else None
        return None

    def class_of(symbol_id):
        for file, syms in symbols_by_file.items():
            for r in syms:
                if r["id"] == symbol_id and r["kind"] == "class":
                    return file, r["qualname"]
        return None, None

    def inner_ctx(ctx, name):
        if ctx == ("module",):
            return ("func", name)
        if ctx[0] == "class":
            return ("method", ctx[1], name)
        return ctx

    def enclosing_for(node, enclosing):
        # a def matching a production symbol row or a test row starts a new
        # resolution scope; a nested def keeps the enclosing scope (7.0a:
        # a def nested inside a symbol takes the class of that symbol)
        sym_id = enclosing[0]
        test_id = enclosing[1]
        class_name = enclosing[3]
        if enclosing[0] is None:
            for r in own:
                if r["start_line"] == node.lineno and r["start_column"] == node.col_offset:
                    sym_id = r["id"]
                    if r["kind"] == "method":
                        class_name = r["qualname"].split(".")[0]
                    break
        if enclosing[1] is None and enclosing[0] is None:
            test_id = test_rows.get(node.lineno, test_id)
        return (sym_id, test_id, node, class_name)

    def handle_call(node, enclosing):
        cls = classes.get((node.lineno, node.col_offset))
        if cls not in ("resolve_production", "resolve_test"):
            if cls == "non_test_context":
                unresolved.append({
                    "file": rel, "line": node.lineno, "column": node.col_offset,
                    "reason": "non_test_context",
                    "text": ast.get_source_segment(source, node) or "",
                })
            return
        func = node.func
        result = ("no_record", None)
        if isinstance(func, ast.Name):
            result = resolve_name(func.id)
        elif isinstance(func, ast.Attribute):
            if isinstance(func.value, ast.Name):
                alias = func.value.id
                if alias in ("self", "cls") and enclosing[3]:
                    rows = _methods(own, enclosing[3])
                    if func.attr in rows:
                        result = ("resolved", rows[func.attr]["id"])
                elif enclosing[2] is not None and _assigned_in(enclosing[2], alias) is not None:
                    class_id = resolve_constructor(_assigned_in(enclosing[2], alias))
                    if class_id:
                        file, cname = class_of(class_id)
                        if cname:
                            rows = _methods(symbols_by_file.get(file, []), cname)
                            if func.attr in rows:
                                result = ("resolved", rows[func.attr]["id"])
                else:
                    result = resolve_attr(alias, func.attr)
            else:
                result = ("qualified_call_unsupported", None)
        if result[0] == "resolved":
            if cls == "resolve_production" and enclosing[0]:
                calls.append({
                    "caller": enclosing[0], "callee": result[1],
                    "line": node.lineno, "column": node.col_offset,
                    "text": ast.get_source_segment(source, node) or "",
                })
            elif cls == "resolve_test" and enclosing[1]:
                tested_by.append({
                    "symbol": result[1], "test": enclosing[1],
                    "call_line": node.lineno,
                })
        elif result[0] in ("ambiguous_name", "qualified_call_unsupported"):
            entry = {
                "file": rel, "line": node.lineno, "column": node.col_offset,
                "reason": result[0],
                "text": ast.get_source_segment(source, node) or "",
            }
            if result[1]:
                entry["candidates"] = result[1]
            unresolved.append(entry)

    def walk(node, ctx, enclosing):
        if isinstance(node, ast.Call):
            handle_call(node, enclosing)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                walk(dec, ctx, enclosing)
            inner_enclosing = enclosing_for(node, enclosing)
            inner = inner_ctx(ctx, node.name)
            for stmt in node.body:
                walk(stmt, inner, inner_enclosing)
            return
        if isinstance(node, ast.ClassDef):
            for dec in node.decorator_list:
                walk(dec, ctx, enclosing)
            inner = ("class", node.name) if ctx == ("module",) else ctx
            for stmt in node.body:
                walk(stmt, inner, enclosing)
            return
        for child in ast.iter_child_nodes(node):
            walk(child, ctx, enclosing)

    for stmt in tree.body:
        walk(stmt, ("module",), (None, None, None, None))

    return {"calls": calls, "tested_by": tested_by, "unresolved": unresolved,
            "class_counts": class_counts}


def _assigned_in(func_node, var):
    """The constructor call assigned to var in this function, if simple."""
    found = None
    for node in ast.walk(func_node):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id == var and isinstance(node.value, ast.Call):
                found = node.value
    return found
