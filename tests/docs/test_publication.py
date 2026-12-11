"""Acceptance test for the final publication script (M7.8, R-015)."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "publish_final.sh"

UNCONDITIONAL = [
    "README.md", "LICENSE", "SUBMISSION.md", "repo.json", "pyproject.toml",
    "scripts/check.sh", "src/reposhard/cli.py", "src/reposhard/indexer.py",
    "shards/current",
]


def run_script(args, env_extra=None, cwd=ROOT):
    env = dict(os.environ)
    env.pop("REPOSHARD_CLEAN_CLONE_DEPTH", None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(["sh", str(SCRIPT)] + list(args), capture_output=True, text=True,
                          env=env, cwd=str(cwd), check=False)


def make_remote(tmp):
    """A bare repository standing in for origin, seeded with the real HEAD."""
    bare = tmp / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    subprocess.run(["git", "push", "-q", str(bare), "HEAD:main"], check=True, cwd=str(ROOT))
    return bare


class DepthGuardTest(unittest.TestCase):
    def test_depth_one_short_circuits(self):
        if not SCRIPT.exists():
            self.fail("scripts/publish_final.sh is absent")
        tmp = Path(tempfile.mkdtemp(prefix="rs-pub-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        bare = make_remote(tmp)
        before = subprocess.run(["git", f"--git-dir={bare}", "rev-parse", "main"],
                                capture_output=True, text=True, check=True).stdout.strip()
        proc = run_script(["--url", str(bare)],
                          env_extra={"REPOSHARD_CLEAN_CLONE_DEPTH": "1",
                                     "REPOSHARD_PUBLISH_SKIP_CHECK": "1"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("nested", proc.stdout.lower() + proc.stderr.lower())
        after = subprocess.run(["git", f"--git-dir={bare}", "rev-parse", "main"],
                               capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(before, after, "a nested run must never push")


class PublicationTest(unittest.TestCase):
    def setUp(self):
        if not SCRIPT.exists():
            self.fail("scripts/publish_final.sh is absent")
        self.tmp = Path(tempfile.mkdtemp(prefix="rs-pub-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bare = make_remote(self.tmp)

    def test_publish_matches_heads_and_clones_artifacts(self):
        proc = run_script(["--url", str(self.bare)],
                          env_extra={"REPOSHARD_PUBLISH_SKIP_CHECK": "1"})
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        local = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                               check=True, cwd=str(ROOT)).stdout.strip()
        remote = subprocess.run(["git", f"--git-dir={self.bare}", "rev-parse", "main"],
                                capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(local, remote)
        # the exact-commit clone inside the script verified the artifacts; the
        # script reports each one
        for artifact in UNCONDITIONAL:
            self.assertIn(artifact, proc.stdout, artifact)
        self.assertIn("PUBLISH_PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()


class MissingRemoteTest(unittest.TestCase):
    def test_missing_remote_records_blocked(self):
        if not SCRIPT.exists():
            self.fail("scripts/publish_final.sh is absent")
        proc = run_script(["--url", str(self._missing())],
                          env_extra={"REPOSHARD_PUBLISH_SKIP_CHECK": "1"})
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("BLOCKED", proc.stdout + proc.stderr)

    def _missing(self):
        return "/nonexistent-remote-xyz.git"
