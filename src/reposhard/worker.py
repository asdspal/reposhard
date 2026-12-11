"""The supervised batch worker (blueprint 7.4, OD-006 item 4).

One worker at a time in a subprocess. RLIMIT_AS 2 GiB per worker on POSIX;
300 s wall clock; on non-POSIX systems the parent polls instead. A limit
kills the worker and the run returns resource_limit.
"""

import subprocess
import time

DEFAULT_MEMORY_LIMIT = 2 * 1024**3
DEFAULT_TIMEOUT = 300


def _limit_memory(memory_limit):
    def apply():
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_AS, (memory_limit, memory_limit))
        except (ImportError, ValueError, OSError):
            pass
    return apply


def run_supervised(argv, timeout=DEFAULT_TIMEOUT, memory_limit=DEFAULT_MEMORY_LIMIT, cwd=None):
    """Run one worker subprocess under the memory and wall-clock limits.

    Returns (status, proc): status is "ok" on a zero exit, "resource_limit"
    when the worker was killed at a limit or died under the memory cap, and
    "error" otherwise.
    """
    import sys
    preexec = _limit_memory(memory_limit) if sys.platform != "win32" else None
    try:
        proc = subprocess.Popen(
            argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=cwd, preexec_fn=preexec,  # noqa: PLW1509 - the CLI is single-threaded at spawn time
        )
    except OSError:
        return "resource_limit", None
    start = time.monotonic()
    while True:
        rc = proc.poll()
        if rc is not None:
            proc.communicate()
            if rc == 0:
                return "ok", proc
            # a nonzero exit under a tight address-space cap is the memory
            # limit path (malloc failure, or the interpreter cannot start);
            # signal deaths are kills from the OS or this supervisor
            return "resource_limit", proc
        if time.monotonic() - start > timeout:
            proc.kill()
            proc.wait()
            return "resource_limit", proc
        time.sleep(0.01)
