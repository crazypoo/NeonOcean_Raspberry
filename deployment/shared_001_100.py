"""Print the read-only SHARED-001..100 final closure report.

Without ``--strict`` this is a progress/report command and exits successfully
even while evidence is pending.  ``--strict`` is the release/acceptance gate:
any partial/open task or missing physical evidence returns non-zero.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from services import shared_full_gate


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--progress", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    evidence = None if args.evidence is None else shared_full_gate.load_evidence(args.evidence)
    result = shared_full_gate.report(args.progress, evidence=evidence)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if not args.strict or shared_full_gate.strict_ready(result) else 1


if __name__ == "__main__":
    sys.exit(main())

