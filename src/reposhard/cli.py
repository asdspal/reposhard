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
    index_parser.add_argument("--vector", action="store_true",
                              help="store module summary embeddings and build the vector index")
    search_parser = sub.add_parser("search", help="nearest modules of a query text (vector mode)")
    search_parser.add_argument("--out", required=True, help="shard directory of a completed index run")
    search_parser.add_argument("--query", required=True, help="the query text")
    search_parser.add_argument("--k", type=int, default=5, help="number of nearest modules")
    serve_parser = sub.add_parser("serve", help="serve the MCP tools")
    serve_parser.add_argument("transport", choices=["stdio", "http"], help="transport to serve")
    serve_parser.add_argument("--out", required=True,
                              help="shard directory of a completed index run")
    serve_parser.add_argument("--host", default="127.0.0.1", help="HTTP bind host (loopback only)")
    serve_parser.add_argument("--port", type=int, default=8765, help="HTTP listen port")
    args = parser.parse_args(argv)
    if args.command == "serve":
        from reposhard.mcp.adapter import Adapter
        from reposhard.mcp.startup import StartFailure, check_versions
        try:
            check_versions()
        except StartFailure as exc:
            print(str(exc), file=sys.stderr)
            return 1
        adapter = Adapter(args.out)
        if args.transport == "stdio":
            from reposhard.mcp.dispatcher import dispatch
            from reposhard.mcp.stdio import serve_streams
            serve_streams(dispatch)
            adapter.close()
            return 0
        if args.host != "127.0.0.1":
            print("start failure: the MCP listener binds 127.0.0.1 only; "
                  "the start hint: omit --host", file=sys.stderr)
            return 1
        from reposhard.mcp.startup import bind_http
        try:
            server = bind_http(args.port)
        except StartFailure as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"reposhard serve http on 127.0.0.1:{args.port}", file=sys.stderr)
        server.serve_forever()
        return 0
    if args.command == "index":
        from reposhard.errors import ResourceLimit
        from reposhard.git_history import history_depth, is_shallow
        from reposhard.indexer import index
        from reposhard.summary import build_summary

        try:
            manifest = index(args.repo, args.out, vector=args.vector)
        except ResourceLimit as exc:
            print(f"resource_limit: {exc}")
            return 1
        print(f"indexed {args.repo}")
        print("generation: {} ({})".format(manifest["generation"], manifest["publish_status"]))
        print("id8: {}".format(manifest["id8"]))
        print("source_commit: {}".format(manifest["source_commit"]))
        for name in sorted(manifest["shards"]):
            shard = manifest["shards"][name]
            print("{}: nodes={} edges={}".format(name, shard["nodes"], shard["edges"]))
        print(build_summary(manifest.get("skipped", []),
                            is_shallow(args.repo), history_depth(args.repo)))
        return 0
    if args.command == "search":
        import json

        from reposhard.readpath import ReadFailure, open_current

        try:
            handle = open_current(args.out)
        except ReadFailure as exc:
            print(json.dumps({"ok": False, "error": {"code": exc.code, "message": str(exc)}}))
            return 1
        try:
            class _Shim:
                def execute(self, statement, params=None):
                    return handle.execute("skeleton.rl", statement)

            db = _Shim()
            from reposhard.vector import has_embeddings, search_modules
            if not has_embeddings(db):
                print(json.dumps({"ok": False, "error": {
                    "code": "vector_disabled",
                    "message": "the index was built without --vector; rebuild with --vector"}}))
                return 0
            rows = search_modules(db, args.query, args.k)
            print(json.dumps({"ok": True, "rows": rows}))
            return 0
        finally:
            handle.close()
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
