"""Run the provider-neutral PUSH v1 business worker.

The command synchronizes committed background outbox rows into the private
push queue and optionally prints leased provider payloads.  It never sends an
APNs request; a separate adapter must resolve the endpoint digest and call
``acknowledge`` with the exact delivery ID.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from services import push_v1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--push-db", required=True, type=Path)
    parser.add_argument("--source-db", type=Path)
    parser.add_argument("--world-id")
    parser.add_argument("--world-epoch", type=int)
    parser.add_argument("--claim", type=int, default=0)
    parser.add_argument("--now", type=float)
    args = parser.parse_args(argv)
    if (args.source_db is None) != (args.world_id is None or args.world_epoch is None):
        parser.error("--source-db requires --world-id and --world-epoch")
    stamp = args.now
    with sqlite3.connect(args.push_db) as push_db:
        push_v1.create(push_db)
        result = {}
        if args.source_db is not None:
            with sqlite3.connect(args.source_db) as source_db:
                result["sync"] = push_v1.sync_outbox(
                    source_db,
                    push_db,
                    world_id=args.world_id,
                    world_epoch=args.world_epoch,
                    now=stamp,
                )
        if args.claim:
            result["claims"] = push_v1.claim(push_db, now=stamp, limit=args.claim)
        result["status"] = push_v1.status(push_db)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())

