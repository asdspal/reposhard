"""Shared budget accounting for both benchmark arms (OD-004 item 5)."""
import time

import tiktoken

INVOCATION_LIMIT = 42
BYTE_LIMIT = 65536
TOKEN_LIMIT = 8192
WALL_LIMIT_SECONDS = 60

_encoding = None


def encoding():
    global _encoding
    if _encoding is None:
        _encoding = tiktoken.get_encoding("cl100k_base")
    return _encoding


class Budget:
    """Counts invocations, returned-output bytes and tokens, and wall time.

    The first limit reached stops the arm: spend() returns False once a budget
    is exhausted, and the invocation count never exceeds the limit."""

    def __init__(self, overrides=None):
        self.invocations = 0
        self.bytes = 0
        self.tokens = 0
        self.started = time.monotonic()
        self.stopped_by = None
        # test seam only: benchmark runs never pass overrides (OD-004 item 5)
        self._limits = {
            "invocations": INVOCATION_LIMIT,
            "bytes": BYTE_LIMIT,
            "tokens": TOKEN_LIMIT,
            "wall_seconds": WALL_LIMIT_SECONDS,
        }
        if overrides:
            self._limits.update(overrides)

    def wall_seconds(self):
        return time.monotonic() - self.started

    def exhausted(self):
        if self.stopped_by:
            return True
        if self.invocations >= self._limits["invocations"]:
            self.stopped_by = "invocations"
        elif self.bytes >= self._limits["bytes"]:
            self.stopped_by = "bytes"
        elif self.tokens >= self._limits["tokens"]:
            self.stopped_by = "tokens"
        elif self.wall_seconds() >= self._limits["wall_seconds"]:
            self.stopped_by = "wall_seconds"
        return self.stopped_by is not None

    def spend(self, output_text=""):
        """Record one invocation returning output_text. False when a budget is reached."""
        if self.exhausted():
            return False
        self.invocations += 1
        data = output_text.encode("utf-8")
        self.bytes += len(data)
        self.tokens += len(encoding().encode(output_text))
        return not self.exhausted()

    def report(self):
        return {
            "invocations": self.invocations,
            "bytes": self.bytes,
            "tokens": self.tokens,
            "wall_seconds": round(self.wall_seconds(), 3),
            "budget_stopped": self.stopped_by is not None,
            "stopped_by": self.stopped_by,
            "budgets": {
                "invocations": INVOCATION_LIMIT,
                "bytes": BYTE_LIMIT,
                "tokens": TOKEN_LIMIT,
                "wall_seconds": WALL_LIMIT_SECONDS,
            },
        }
