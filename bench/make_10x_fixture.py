"""Build a 10x synthetic fixture: the pinned tree copied into ten package copies.

The copies are NOT real history — the fixture has one commit containing ten
copies of the pinned psf/requests HEAD tree, each under copyNN/. It exists to
exercise the indexer at 10x file scale, not to measure evolution behaviour.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = "/tmp/requests-76dfda3"


def build(dest, source=SOURCE, copies=10):
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    files = subprocess.run(["git", "-C", source, "ls-files"], capture_output=True,
                           text=True, check=True).stdout.splitlines()
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["git", "-C", source, "archive", "HEAD", "-o", f"{tmp}/tree.tar"],
                       check=True, capture_output=True)
        subprocess.run(["tar", "-xf", f"{tmp}/tree.tar", "-C", tmp],
                       check=True, capture_output=True)
        for i in range(copies):
            target = dest / f"copy{i:02d}"
            for rel in files:
                src = Path(tmp) / rel
                out = target / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                if src.is_symlink():
                    out.symlink_to(os.readlink(src))
                elif src.is_file():
                    shutil.copy2(src, out)
    for args in (["init", "-q"], ["add", "-f", "-A"],
                 ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "10x synthetic"]):
        subprocess.run(["git", "-C", str(dest)] + args, check=True, capture_output=True)
    print(f"built {dest}: {copies} copies x {len(files)} files = {copies * len(files)} tracked files")
    return 0


if __name__ == "__main__":
    sys.exit(build(sys.argv[1]))
