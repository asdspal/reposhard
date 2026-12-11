#!/usr/bin/env python3
"""Disposition helper (OD-012 item 13).

Usage: python scripts/disposition.py <evidence-file> <step> <STATE> <detail>

Appends one line "DISPOSITION <step> <STATE>: <detail>" to the evidence file.
BLOCKED, ADVERSE, UNRESOLVED and PASS exit 0 so the gate reads the recorded
state; FAIL exits 1. Any other state is refused with exit 2.
"""

import sys

STATES_ZERO = {"BLOCKED", "ADVERSE", "UNRESOLVED", "PASS"}


def main(argv):
    if len(argv) < 5:
        print("usage: disposition.py <evidence-file> <step> <STATE> <detail>", file=sys.stderr)
        return 2
    evidence_file, step, state = argv[1], argv[2], argv[3]
    detail = " ".join(argv[4:])
    if state == "FAIL":
        code = 1
    elif state in STATES_ZERO:
        code = 0
    else:
        print("unknown state: {}".format(state), file=sys.stderr)
        return 2
    with open(evidence_file, "a") as fh:
        fh.write("DISPOSITION {} {}: {}\n".format(step, state, detail))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
