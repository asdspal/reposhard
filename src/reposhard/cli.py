"""reposhard command line interface (walking skeleton)."""

import argparse
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="reposhard",
        description="Shard a repository's structure and history into Relate graph files.",
    )
    sub = parser.add_subparsers(dest="command")
    index_parser = sub.add_parser("index", help="index a repository into shard files")
    index_parser.add_argument("repo", help="path to the git repository to index")
    index_parser.add_argument("--out", required=True, help="output directory for the shards")
    args = parser.parse_args(argv)
    if args.command == "index":
        from reposhard.indexer import index

        manifest = index(args.repo, args.out)
        print(f"indexed {args.repo}")
        print("source_commit: {}".format(manifest["source_commit"]))
        for name in sorted(manifest["shards"]):
            shard = manifest["shards"][name]
            print("{}: nodes={} edges={}".format(name, shard["nodes"], shard["edges"]))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
