"""Access guard for the streamable HTTP transport (OD-005 item 6).

Host and Origin loopback rules are the ONLY access control: the server
requires no Authorization header, stores no credential, reads no
RELATE_AUTH variable, and a supplied Authorization header has no effect.
check() is pure and needs no transport.
"""

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _split_host(value):
    value = value.strip().lower()
    if value.startswith("["):
        return value[1:].split("]", 1)[0]
    return value.split(":", 1)[0]


def _host_ok(value):
    if not value:
        return True  # same-machine non-browser clients may omit it
    return _split_host(value) in LOOPBACK_HOSTS


def _origin_ok(value):
    if not value:
        return True  # a missing Origin is not a cross-origin browser request
    rest = value.split("://", 1)[-1]
    return _split_host(rest) in LOOPBACK_HOSTS


def check(host, origin, headers=None):
    """True exactly when both values are missing or loopback.

    The Authorization header is never consulted: credentials play no role
    in the access decision in either direction.
    """
    return _host_ok(host or "") and _origin_ok(origin or "")
