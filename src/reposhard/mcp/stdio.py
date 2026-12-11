"""stdio transport: UTF-8 newline-delimited JSON-RPC (blueprint 14.3).

The reader keeps a 65536-byte buffer cap and never uses readline: input is
read in fixed chunks so an overlong line cannot grow memory. An oversized
line is drained to the next newline without parsing; the reply is id null,
code -32600, data {reason: request_too_large, limit: 65536}, and the
stream closes. Only MCP messages go to stdout.
"""
import json
import sys

LINE_LIMIT = 65536
CHUNK = 8192


def oversized_reply():
    return {
        "jsonrpc": "2.0",
        "id": None,
        "error": {
            "code": -32600,
            "message": "Invalid Request",
            "data": {"reason": "request_too_large", "limit": LINE_LIMIT},
        },
    }


def frame(reply):
    return (json.dumps(reply, separators=(",", ":")) + "\n").encode("utf-8")


def serve(read, write, dispatch, log=lambda msg: None):
    """Frame loop. read(n) -> bytes (b"" at EOF); write(bytes) emits one
    framed reply line; dispatch(text) -> dict or None for a notification."""
    buf = b""
    draining = False
    while True:
        chunk = read(CHUNK)
        if not chunk:
            return  # EOF closes the stream
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            if draining:
                # the oversized line ends here: reply, then close
                write(frame(oversized_reply()))
                return
            if len(line) > LINE_LIMIT:
                write(frame(oversized_reply()))
                return
            if not line.strip():
                continue
            try:
                text = line.decode("utf-8")
            except UnicodeDecodeError:
                write(frame(oversized_reply()))
                return
            reply = dispatch(text)
            if reply is not None:
                write(frame(reply))
        if len(buf) > LINE_LIMIT and not draining:
            # the partial line already exceeds the cap: drop everything read
            # so far and drain to the next newline without parsing
            draining = True
            buf = b""


def serve_streams(dispatch, stdin=None, stdout=None, stderr=None):
    """Run the frame loop on the process streams; logs go to stderr only."""
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    stderr = stderr or sys.stderr

    # os.read returns the bytes the pipe already holds; BufferedReader.read(n)
    # would block until n bytes or EOF and the host's first line would never
    # be answered while its stdin stays open
    fd = stdin.fileno()

    def read(n):
        import os
        return os.read(fd, n)

    def write(data):
        stdout.write(data)
        stdout.flush()

    serve(read, write, dispatch,
          log=lambda msg: print(msg, file=stderr))
