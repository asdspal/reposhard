"""The parse worker child: runs the extraction and writes rows as JSON.

Usage: python -m reposhard.worker_child <repo> <rows.json>
"""

import json
import sys


def main(argv):
    if len(argv) != 3:
        print("usage: python -m reposhard.worker_child <repo> <rows.json>", file=sys.stderr)
        return 2
    from reposhard.indexer import collect

    rows = collect(argv[1])
    with open(argv[2], "w") as fh:
        json.dump(rows, fh)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
