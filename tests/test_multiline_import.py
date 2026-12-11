"""Multi-line parenthesized import statements are stored single-line."""
import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))


def test_multiline_import_statement_collapsed(tmp_path):
    from reposhard.deps import extract_imports
    from reposhard.names import RepoIndex
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "mod.py").write_text("def alpha():\n    return 1\n")
    src = "from pkg.mod import (\n    alpha,\n)\n"
    (tmp_path / "use.py").write_text(src)
    tree = ast.parse(src)
    index = RepoIndex(str(tmp_path))
    rows, _unresolved = extract_imports("use.py", tree, index, str(tmp_path / "use.py"))
    assert rows, "expected the import to resolve"
    for row in rows:
        assert "\n" not in row["statement"], row["statement"]
        assert "\r" not in row["statement"], row["statement"]
