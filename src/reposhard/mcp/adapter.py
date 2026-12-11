"""The RepoShard MCP adapter (OD-005 item 3; OD-012 item 3).

One adapter serves both transports off the three shards of the current
generation. Every tools/call runs through readpath.py and snapshot.py:
marker registration, per-call shard hashing, a private read-only snapshot
materialized from the hashed bytes, the query with the query_budget
applied to each connection, an integrity recheck, and snapshot deletion.
relate serve --mcp is not involved: its tool set is fixed.
"""
import threading

from reposhard.mcp.dispatcher import configure, dispatch
from reposhard.query_budget import budget_override

TOOLS = ("reposhard_orient", "reposhard_blast_radius", "reposhard_hidden_coupling")


class Adapter:
    def __init__(self, shards_dir):
        self.shards_dir = shards_dir
        configure(shards_dir)
        self._http = None
        self._thread = None

    def call_stdio_line(self, line):
        """Run one JSON-RPC line through the shared dispatcher and unwrap
        the tool envelope."""
        reply = dispatch(line)
        assert reply and "result" in reply, reply
        return reply["result"]["structuredContent"]

    def serve_http_background(self, port):
        from reposhard.mcp.startup import bind_http
        self._http = bind_http(port)
        self._thread = threading.Thread(target=self._http.serve_forever, daemon=True)
        self._thread.start()
        url = f"http://127.0.0.1:{self._http.server_address[1]}"
        return self._thread, url

    def stop_http(self):
        if self._http is not None:
            self._http.shutdown()
            self._http.server_close()
            self._http = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def run_tool_with_budget(self, name, arguments, budget_ms):
        """Test seam: run one tool with the per-call budget pinned."""
        from reposhard.tools.blast import reposhard_blast_radius
        from reposhard.tools.hidden import reposhard_hidden_coupling
        from reposhard.tools.orient import reposhard_orient

        funcs = {
            "reposhard_orient": lambda: reposhard_orient(
                self.shards_dir, arguments.get("query"), arguments.get("k")),
            "reposhard_blast_radius": lambda: reposhard_blast_radius(
                self.shards_dir, arguments.get("symbol_id"), arguments.get("depth")),
            "reposhard_hidden_coupling": lambda: reposhard_hidden_coupling(
                self.shards_dir, arguments.get("file_path"), arguments.get("min_weight")),
        }
        with budget_override(budget_ms):
            return funcs[name]()

    def close(self):
        self.stop_http()
        configure(None)
