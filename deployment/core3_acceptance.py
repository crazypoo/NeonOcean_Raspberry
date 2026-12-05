"""Read-only CORE3 execution and recovery gate.

This command is safe to run against a live or stopped world: it opens the
SQLite file read-only and never changes snapshots, journals, checkpoints or
hardware state.  ``--strict`` is used by acceptance jobs and fails when an
unresolved execution row or a corrupted committed receipt is found.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from services import shared_core3


def inspect(root: Path) -> dict:
    root = Path(root).resolve()
    path = root / "world.sqlite3"
    if not path.is_file():
        return {"version": shared_core3.VERSION, "root": str(root), "initialized": False,
                "ok": True, "pending": [], "committed": 0, "rows": []}
    uri = path.as_uri() + "?mode=ro"
    try:
        with sqlite3.connect(uri, uri=True, timeout=1) as db:
            db.execute("PRAGMA query_only=ON")
            status = shared_core3.recovery_status(db)
            rows = shared_core3.audit(db, allow_prepared=True)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError) as exc:
        return {"version": shared_core3.VERSION, "root": str(root), "initialized": True,
                "ok": False, "error": str(exc)[:240], "pending": [], "committed": 0, "rows": []}
    return {"version": shared_core3.VERSION, "root": str(root), "initialized": True,
            "ok": status["ok"], "pending": status["pending"], "committed": status["committed"], "rows": rows}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    result = inspect(args.root)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if result["ok"] or not args.strict else 1


if __name__ == "__main__":
    sys.exit(main())

