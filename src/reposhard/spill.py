"""Spill sorted pair runs to disk before the in-memory budget is exceeded
(OD-002 item 11, blueprint 7.4, M1.6).

Pair observations accumulate in memory; when the buffer reaches the memory
budget it is sorted and written as one run file. finish() merges every run
with heapq.merge plus the remaining buffer and counts pairs. Temp bytes are
counted and ResourceLimit is raised above the 2 GiB cap. Each run file is
closed before the merge.
"""

import heapq
import itertools
import json
import os

from reposhard.errors import ResourceLimit

DISK_CAP_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB temp cap (OD-002 item 11)


class SpillPairCounter:
    """Counts unordered pair observations with a disk spill path."""

    def __init__(self, temp_dir, mem_budget_pairs=1000000, disk_cap_bytes=DISK_CAP_BYTES):
        self.temp_dir = temp_dir
        self.mem_budget_pairs = mem_budget_pairs
        self.disk_cap_bytes = disk_cap_bytes
        self.buffer = []
        self.runs = []
        self.runs_written = 0
        self.temp_bytes = 0

    def add(self, commit_files):
        files = sorted(commit_files)
        for a, b in itertools.combinations(files, 2):
            self.buffer.append((a, b))
        if len(self.buffer) >= self.mem_budget_pairs:
            self._spill()

    def _write_run(self, observations):
        os.makedirs(self.temp_dir, exist_ok=True)
        lines = sorted(json.dumps([a, b]) for a, b in observations)
        path = os.path.join(self.temp_dir, f"run_{self.runs_written:05d}.jsonl")
        with open(path, "w") as fh:
            for line in lines:
                encoded = line + "\n"
                self.temp_bytes += len(encoded.encode("utf-8"))
                if self.temp_bytes > self.disk_cap_bytes:
                    fh.close()
                    raise ResourceLimit(
                        f"spill temp bytes {self.temp_bytes} exceed the {self.disk_cap_bytes} cap")
                fh.write(encoded)
        self.runs.append(path)
        self.runs_written += 1

    def _spill(self):
        if self.buffer:
            self._write_run(self.buffer)
            self.buffer = []

    def finish(self):
        """Merge every run and the remaining buffer; return pair counts."""
        streams = []
        files = []
        try:
            for path in self.runs:
                fh = open(path)  # noqa: SIM115 - files close in the finally below, after the merge
                files.append(fh)
                streams.append(line.rstrip("\n") for line in fh)
            if self.buffer:
                streams.append(iter(sorted(json.dumps([a, b]) for a, b in self.buffer)))
            counts = {}
            merged = heapq.merge(*streams) if streams else iter([])
            for line in merged:
                a, b = json.loads(line)
                key = (a, b)
                counts[key] = counts.get(key, 0) + 1
            return counts
        finally:
            for fh in files:
                fh.close()
