"""M2.7 acceptance: parser limits and the skipped-file summary."""
import ast
import subprocess
import sys
import tempfile
from pathlib import Path

from reposhard.limits import ast_depth, classify_path, source_with_depth

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def test_depth_boundary_100_indexed_101_too_deep():
    src100 = source_with_depth(100)
    src101 = source_with_depth(101)
    assert ast_depth(ast.parse(src100)) == 100
    assert ast_depth(ast.parse(src101)) == 101
    assert classify_path("m.py", len(src100), ast_depth(ast.parse(src100))) is None
    assert classify_path("m.py", len(src101), ast_depth(ast.parse(src101))) == "too_deep"


def test_extension_classification():
    assert classify_path("app.js", 10, None) == "unsupported_language"
    assert classify_path("readme.md", 10, None) == "non_source"
    assert classify_path("blob.bin", 10, None) == "non_source"
    assert classify_path("mod.py", 10, 5) is None


def test_file_too_large():
    assert classify_path("big.py", 2 * 1024 * 1024 + 1, None) == "file_too_large"
    assert classify_path("ok.py", 2 * 1024 * 1024, None) is None


def test_cli_summary_lists_every_reason():
    with tempfile.TemporaryDirectory() as tmp:
        import os
        import shutil
        work = Path(tmp) / "limits"
        shutil.copytree(str(FIXTURES / "limits"), str(work))
        # generated cases (OD-012 item 10): 2 MiB file and depth-101 file
        (work / "big.py").write_text("x = 1\n" + "#" * (2 * 1024 * 1024))
        (work / "deep.py").write_text(source_with_depth(101))
        # non-UTF-8 module written from explicit bytes (OD-015 item 2)
        (work / "latin.py").write_bytes(b"x = \xe9\n")
        import subprocess as sp
        sp.run(["git", "init", "-q", "-b", "main"], cwd=str(work), check=True,
               capture_output=True)
        sp.run(["git", "add", "-A"], cwd=str(work), check=True, capture_output=True,
               env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
        sp.run(["git", "commit", "-q", "-m", "init"], cwd=str(work), check=True,
               capture_output=True,
               env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
        out = Path(tmp) / "out"
        proc = subprocess.run(
            [sys.executable, "-m", "reposhard", "index", str(work), "--out", str(out)],
            capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr
        for reason in ("unsupported_language", "non_source", "file_too_large", "too_deep", "parse_error"):
            assert reason in proc.stdout, f"missing {reason} in summary:\n{proc.stdout}"
        assert "big.py" in proc.stdout
        assert "deep.py" in proc.stdout
        assert "latin.py" in proc.stdout
        assert "app.js" in proc.stdout
