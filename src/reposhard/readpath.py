"""Read path (blueprint 7.6, OD-005 item 5, OD-003 item 13).

Open sequence: read the current pointer; register a reader marker in
generations/<gen>/readers/<pid>-<random> before opening any shard; parse the
manifest; verify each shard's sha256 against the manifest. A failed open is
retried up to three times, 25 ms apart; if the pointer name changed during
the attempts the result is generation_changed, otherwise the specific code
of the last failed attempt. shard_tampered is not retried.
"""

import atexit
import json
import os
import secrets
import time

import relate

from reposhard.generation import shard_sha256

QUERY_COUNTER = [0]
SCHEMA_VERSION = 1
RETRIES = 3
RETRY_WAIT = 0.025

_live_markers = []


class ReadFailure(Exception):
    """One of the blueprint 7.6 codes; the only way the read path fails."""

    def __init__(self, code, detail=""):
        super().__init__("{}: {}".format(code, detail) if detail else code)
        self.code = code
        self.detail = detail


def _remove_marker(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _cleanup_markers():
    for path in list(_live_markers):
        _remove_marker(path)


atexit.register(_cleanup_markers)


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def remove_stale_markers(readers_dir):
    """A marker whose PID is no longer alive is stale and removed (7.6 step 5)."""
    try:
        names = os.listdir(readers_dir)
    except OSError:
        return
    for name in names:
        pid_text = name.split("-", 1)[0]
        try:
            pid = int(pid_text)
        except ValueError:
            continue
        if not _pid_alive(pid):
            _remove_marker(os.path.join(readers_dir, name))


class Handle:
    """An open generation: marker held, hashes verified, queries counted."""

    def __init__(self, generation, gen_dir, manifest, marker_path):
        self.generation = generation
        self.gen_dir = gen_dir
        self.manifest = manifest
        self.marker_path = marker_path
        self._dbs = {}

    def execute(self, shard, statement):
        QUERY_COUNTER[0] += 1
        if shard not in self._dbs:
            self._dbs[shard] = relate.connect(
                os.path.join(self.gen_dir, shard), read_only=True)
        return list(self._dbs[shard].execute(statement))

    def verify(self):
        """Per-call re-verification (OD-003 item 13): hash every shard."""
        for name, entry in sorted(self.manifest["shards"].items()):
            path = os.path.join(self.gen_dir, name)
            if not os.path.exists(path):
                raise ReadFailure("shard_missing", name)
            if shard_sha256(path) != entry["sha256"]:
                raise ReadFailure("shard_tampered",
                                  "{} of {}".format(name, self.generation))

    def close(self):
        for db in self._dbs.values():
            db.close()
        self._dbs = {}
        _remove_marker(self.marker_path)
        if self.marker_path in _live_markers:
            _live_markers.remove(self.marker_path)


def _attempt(out_dir):
    pointer = os.path.join(out_dir, "current")
    try:
        with open(pointer) as fh:
            generation = fh.read().strip()
    except OSError:
        raise ReadFailure("no_current_generation", pointer)
    gen_dir = os.path.join(out_dir, "generations", generation)
    if not os.path.isdir(gen_dir):
        raise ReadFailure("generation_missing", generation)

    readers = os.path.join(gen_dir, "readers")
    os.makedirs(readers, exist_ok=True)
    remove_stale_markers(readers)
    marker_path = os.path.join(
        readers, "{}-{}".format(os.getpid(), secrets.token_hex(4)))
    with open(marker_path, "w") as fh:
        fh.write(str(os.getpid()))
    _live_markers.append(marker_path)

    try:
        manifest_path = os.path.join(gen_dir, "manifest.json")
        try:
            with open(manifest_path) as fh:
                manifest = json.load(fh)
        except (OSError, ValueError):
            raise ReadFailure("manifest_missing", generation)
        if manifest.get("generation") != generation:
            raise ReadFailure("generation_mismatch",
                              "{} != {}".format(manifest.get("generation"), generation))
        if manifest.get("schema_version") != SCHEMA_VERSION:
            raise ReadFailure("generation_mismatch", "schema_version")
        handle = Handle(generation, gen_dir, manifest, marker_path)
        handle.verify()
        return handle
    except Exception:
        _remove_marker(marker_path)
        if marker_path in _live_markers:
            _live_markers.remove(marker_path)
        raise


def open_current(out_dir, retries=RETRIES, retry_wait=RETRY_WAIT, on_retry=None):
    """Open the current generation. on_retry(attempt) is a test-only hook that
    runs before each retry (used to flip the pointer in the generation_changed
    fixture)."""
    first_pointer = None
    try:
        with open(os.path.join(out_dir, "current")) as fh:
            first_pointer = fh.read().strip()
    except OSError:
        pass
    last = None
    for attempt in range(retries + 1):
        if attempt:
            if on_retry:
                on_retry(attempt)
            time.sleep(retry_wait)
        try:
            return _attempt(out_dir)
        except ReadFailure as exc:
            if exc.code == "shard_tampered":
                raise
            last = exc
    try:
        with open(os.path.join(out_dir, "current")) as fh:
            final_pointer = fh.read().strip()
    except OSError:
        final_pointer = None
    if first_pointer is not None and final_pointer != first_pointer:
        raise ReadFailure("generation_changed",
                          "{} -> {}".format(first_pointer, final_pointer))
    raise last
