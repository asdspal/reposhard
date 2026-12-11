"""Shared error kinds (blueprint 7.4 limit behaviour)."""


class ResourceLimit(Exception):
    """A memory, pair, or disk budget was exceeded (resource_limit)."""


class RepoTooLarge(Exception):
    """A repository limit was exceeded before or during the index (repo_too_large)."""
