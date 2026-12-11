"""M4.5: startup, version identity, and bind failure (14.3, NFR-08, A-012)."""
import socket
import time

import pytest

from reposhard.mcp.startup import (
    StartFailure,
    bind_http,
    check_versions,
)


def test_version_check_reads_installed_metadata():
    # the installed relate-db matches the pin in this environment
    check_versions()  # no raise


def test_version_mismatch_fails_at_start(monkeypatch):
    import importlib.metadata as md
    monkeypatch.setattr(md, "version", lambda dist: "0.0.0" if dist == "relate-db" else "1.0.0")
    with pytest.raises(StartFailure) as excinfo:
        check_versions()
    assert "1.6.0" in str(excinfo.value)


def test_bind_failure_raises_start_failure():
    # occupy a port, then binding it must fail with the start hint
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    port = blocker.getsockname()[1]
    try:
        with pytest.raises(StartFailure) as excinfo:
            bind_http(port)
        assert "start hint" in str(excinfo.value) or "--port" in str(excinfo.value)
    finally:
        blocker.close()


def test_free_port_binds():
    server = bind_http(0)
    assert server.server_address[0] == "127.0.0.1"
    server.server_close()


def test_nothing_on_stdout_before_initialize(capsys):
    check_versions()
    server = bind_http(0)
    server.server_close()
    assert capsys.readouterr().out == ""


def test_initialize_is_answered_within_ten_seconds():
    """A-012: a stdio server answers initialize well inside the limit."""
    import json
    import subprocess
    import sys
    start = time.monotonic()
    proc = subprocess.run(
        [sys.executable, "-m", "reposhard", "serve", "stdio", "--out", "/tmp"],
        input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n",
        capture_output=True, text=True, timeout=15, check=False)
    elapsed = time.monotonic() - start
    lines = proc.stdout.splitlines()
    assert lines, "no reply"
    assert json.loads(lines[0])["result"]["serverInfo"]["name"] == "reposhard"
    assert elapsed < 10.0, elapsed
