"""Name resolution (blueprint 7.0a rules 1-4, OD-004 item 7, spike S-19).

bind_from_import implements the from-import precedence: submodule first, then
the exported definition; structural conflicts are ambiguous_import.
"""

import ast
import os


class RepoIndex:
    """The .py files of one repository and their module names."""

    def __init__(self, root):
        self.root = str(root)
        self.files = []
        for base, dirs, names in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if d not in (".git", "__pycache__"))
            for name in sorted(names):
                if name.endswith(".py"):
                    rel = os.path.relpath(os.path.join(base, name), self.root).replace(os.sep, "/")
                    self.files.append(rel)
        self.files.sort()
        self._set = set(self.files)

    def source(self, rel):
        with open(os.path.join(self.root, rel), errors="replace") as fh:
            return fh.read()

    def has(self, rel):
        return rel in self._set

    def module_file(self, dotted):
        """Repository file for a dotted module name, or None."""
        base = dotted.replace(".", "/")
        if self.has(base + ".py"):
            return base + ".py"
        if self.has(base + "/__init__.py"):
            return base + "/__init__.py"
        return None

    def package_of(self, relpath):
        """Dotted package path of one file, one dot per level up for relative imports."""
        parts = relpath.split("/")[:-1]
        return ".".join(parts)

    def resolve_module(self, relpath, module, level):
        """Absolute dotted name for an ImportFrom module+level in one file."""
        if level == 0:
            return module or ""
        package = self.package_of(relpath).split(".") if self.package_of(relpath) else []
        keep = len(package) - (level - 1)
        if keep < 0:
            return module or ""
        prefix = ".".join(package[:keep])
        if module:
            return f"{prefix}.{module}" if prefix else module
        return prefix


def top_level_def_lines(source, name):
    tree = ast.parse(source)
    return [n.lineno for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name]


def repo_module_files(root):
    return RepoIndex(root)


def bind_from_import(index, module, name):
    """Blueprint 7.0a rule 2 for `from module import name` (spike S-19 part A)."""
    base = module.replace(".", "/")
    if not index.has(base + ".py") and not index.has(base + "/__init__.py"):
        return ("external_import", None)
    sub_a = f"{base}/{name}.py"
    sub_b = f"{base}/{name}/__init__.py"
    has_a = index.has(sub_a)
    has_b = index.has(sub_b)
    if has_a and has_b:
        return ("ambiguous_import", [sub_a, sub_b])
    if has_a or has_b:
        return ("submodule", sub_a if has_a else sub_b)
    init = base + ".py" if index.has(base + ".py") else f"{base}/__init__.py"
    lines = top_level_def_lines(index.source(init), name) if index.has(init) else []
    if len(lines) == 1:
        return ("definition", (init, lines[0]))
    if len(lines) > 1:
        return ("ambiguous_import", [f"{init}:{n}" for n in lines])
    return ("unresolved_import", None)
