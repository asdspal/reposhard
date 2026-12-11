"""Acceptance test: vector index modes, off by default and on with --vector (M7.6, R-026)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TINY = ROOT / "tests" / "fixtures" / "tiny"


def git_repo_with_tiny(target):
    shutil.copytree(TINY / "pkg", target / "pkg")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t",
                  "commit", "-qm", "init"]):
        subprocess.run(["git", "-C", str(target)] + args, check=True)


def run_cli(*args):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    return subprocess.run([sys.executable, "-m", "reposhard"] + list(args),
                          capture_output=True, text=True, env=env, cwd=str(ROOT), check=False)


class VectorModesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rs-vec-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git_repo_with_tiny(self.repo)

    def test_off_by_default_stores_nothing_and_disables_search(self):
        out = self.tmp / "novec"
        proc = run_cli("index", str(self.repo), "--out", str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        # no counter file or vector marker left behind
        for path in out.rglob("*"):
            self.assertNotIn("vector", path.name.lower(), path)
            self.assertNotIn("emb", path.name.lower(), path)
        search = run_cli("search", "--out", str(out), "--query", "parse", "--k", "5")
        reply = json.loads(search.stdout)
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error"]["code"], "vector_disabled")

    def test_on_stores_embeddings_and_searches(self):
        out = self.tmp / "vec"
        proc = run_cli("index", str(self.repo), "--out", str(out), "--vector")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        search = run_cli("search", "--out", str(out), "--query", "parse", "--k", "5")
        reply = json.loads(search.stdout)
        self.assertTrue(reply["ok"], reply)
        self.assertTrue(reply["rows"], "expected at least one nearest-module row")
        for row in reply["rows"]:
            self.assertIn("path", row)
            self.assertIn("score", row)


if __name__ == "__main__":
    unittest.main()
