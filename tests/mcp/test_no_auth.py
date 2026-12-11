"""M4.7: no credentials; Host and Origin rules are the only access control
(OD-005 item 6). guard.check needs no transport."""

from reposhard.mcp.guard import check


def test_loopback_host_and_origin_accepted():
    assert check("127.0.0.1:8765", "http://localhost:8765", {}) is True
    assert check("localhost", None, {}) is True
    assert check("127.0.0.1", "http://127.0.0.1:8765", {}) is True


def test_missing_headers_accepted_for_non_browser_hosts():
    # urllib and other same-machine clients send no Origin; the rule refuses
    # only a non-loopback value, not a missing one
    assert check("127.0.0.1:8765", None, {}) is True
    assert check(None, None, {}) is True


def test_foreign_host_refused():
    assert check("example.com", None, {}) is False
    assert check("evil.example.com:8765", None, {}) is False


def test_foreign_origin_refused():
    assert check("127.0.0.1:8765", "https://evil.example.com", {}) is False


def test_authorization_header_changes_nothing():
    assert check("127.0.0.1", None, {"Authorization": "Bearer x"}) is True
    assert check("example.com", None, {"Authorization": "Bearer x"}) is False


def test_no_relate_auth_variable_is_read(monkeypatch):
    # the guard must not consult RELATE_AUTH or any credential variable
    monkeypatch.setenv("RELATE_AUTH", "some-token")
    assert check("example.com", None, {}) is False
    assert check("127.0.0.1", None, {}) is True
