"""Acceptance test: the nearest module equals the independent hand computation (M7.6)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from reposhard.embed import embed

MODULES = {
    "pkg/parse_config.py": '"""Parse configuration tokens into settings."""\n\n\ndef parse(x):\n    return x\n',
    "pkg/network_io.py": '"""Network configuration endpoints over http."""\n\n\ndef fetch(x):\n    return x\n',
    "pkg/linalg.py": '"""Matrix multiplication helpers for linear algebra."""\n\n\ndef matmul(x):\n    return x\n',
}
QUERY = "parse configuration"


def hand_nearest(query, summaries, k):
    """Independent cosine ranking over the fixture summaries."""
    qv = embed(query)
    scored = []
    for path, summary in summaries.items():
        sv = embed(summary)
        dot = sum(a * b for a, b in zip(qv, sv))
        # relate reports cosine rescaled into [0, 1]: (1 + cosine) / 2 — verified
        # against the pinned engine with known unit vectors (cosine 0.5 reads 0.75)
        scored.append((path, (1.0 + dot) / 2.0))
    scored.sort(key=lambda pair: (-pair[1], pair[0]))
    return scored[:k]


class NearestModuleTest(unittest.TestCase):
    def test_nearest_matches_hand_computation(self):
        tmp = Path(tempfile.mkdtemp(prefix="rs-near-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        repo = tmp / "repo"
        (repo / "pkg").mkdir(parents=True)
        for rel, text in MODULES.items():
            (repo / rel).write_text(text)
        for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t",
                      "commit", "-qm", "init"]):
            subprocess.run(["git", "-C", str(repo)] + args, check=True)
        out = tmp / "vec"
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT / "src")
        subprocess.run([sys.executable, "-m", "reposhard", "index", str(repo), "--out", str(out),
                        "--vector"], check=True, env=env, cwd=str(ROOT), capture_output=True)
        proc = subprocess.run([sys.executable, "-m", "reposhard", "search", "--out", str(out),
                               "--query", QUERY, "--k", "3"],
                              check=True, env=env, cwd=str(ROOT), capture_output=True, text=True)
        reply = json.loads(proc.stdout)
        self.assertTrue(reply["ok"], reply)
        self.assertEqual(len(reply["rows"]), 3, reply)

        # independent hand computation: read summaries from the fixture source
        from reposhard.skeleton import module_summary
        summaries = {rel: module_summary(text) for rel, text in MODULES.items()}
        want = hand_nearest(QUERY, summaries, 3)
        # the hand ranking must be discriminate: distinct scores, or the test is vacuous
        scores = [score for _path, score in want]
        self.assertEqual(len(set(scores)), 3, f"degenerate tie in hand computation: {want}")
        got_paths = [row["path"] for row in reply["rows"]]
        want_paths = [path for path, _score in want]
        self.assertEqual(got_paths, want_paths)
        for row, (_path, score) in zip(reply["rows"], want):
            self.assertAlmostEqual(row["score"], score, places=5)


if __name__ == "__main__":
    unittest.main()
