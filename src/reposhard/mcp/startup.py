"""Startup rules (blueprint 14.3; NFR-08; A-012).

The version check reads the installed relate-db metadata and compares it
with the pin 1.6.0 - a mismatch fails the start with the install hint. A
bind failure exits 1 with the start hint. Nothing goes to stdout before
initialize is answered.
"""
import importlib.metadata

from reposhard.mcp.dispatcher import RELATE_DB_PIN
from reposhard.mcp.http import make_server

INSTALL_HINT = "install the pinned version with: pip install relate-db==1.6.0"
START_HINT = "the start hint: free the port or pass --port"


class StartFailure(Exception):
    """Startup cannot complete; the CLI exits with code 1."""


def check_versions():
    """The installed relate-db must equal the pin; reads installed metadata."""
    try:
        installed = importlib.metadata.version("relate-db")
    except importlib.metadata.PackageNotFoundError:
        raise StartFailure(f"relate-db is not installed; {INSTALL_HINT}")
    if installed != RELATE_DB_PIN:
        raise StartFailure(
            f"relate-db {installed} does not match the pin {RELATE_DB_PIN}; {INSTALL_HINT}")


def bind_http(port):
    """Bind the streamable HTTP server or fail with the start hint."""
    try:
        return make_server("127.0.0.1", port)
    except OSError as exc:
        raise StartFailure(f"start failure: {exc}; {START_HINT}")
