import sys
from pathlib import Path

# isolated_deps.py lives in tests/index and is shared across suites
sys.path.insert(0, str(Path(__file__).parent / "index"))
