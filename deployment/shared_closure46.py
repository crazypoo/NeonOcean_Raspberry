"""Read-only acceptance report for SHARED closures 4--6.

The command never starts discovery, changes trust, edits layout, mutates a
world or activates an OTA.  It only consumes the private runtime mailbox and,
when supplied, validates a separately recorded physical evidence manifest.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from services import shared_closure46 as closure
from services import shared_status


def inspect(runtime: Path, scope: dict, physical_manifest: Path | None = None) -> dict:
    runtime = Path(runtime)
    report = {
        "version": closure.VERSION,
        "scope": dict(scope),
        "closure4": {"state": "not_observed", "ecologyWrites": False},
        "closure5": {"state": "not_observed", "ecologyWrites": False},
        "closure6": {"state": "pending_physical_evidence", "ecologyWrites": False},
        "ok": False,
    }
    if runtime.is_dir():
        try:
            raw = shared_status.load(runtime, scope)
            mesh = raw.get("closure46")
            if isinstance(mesh, dict):
                report["closure4"] = {
                    "state": mesh.get("phase", "independent"),
                    "partitioned": bool(mesh.get("partitioned")),
                    "rejoined": bool(mesh.get("rejoined")),
                    "ecologyWrites": False,
                }
                display_value = mesh.get("display")
                if isinstance(display_value, dict):
                    presented = bool(display_value.get("presented"))
                    try:
                        presented = presented or shared_status.query(runtime, scope).get("displayTilePresented") is True
                    except (OSError, ValueError, TypeError, KeyError, AttributeError):
                        pass
                    report["closure5"] = {
                        "state": display_value.get("mode", "observation"),
                        "presented": presented,
                        "ecologyWrites": False,
                    }
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            report["error"] = "runtime mailbox unavailable or invalid"
    if physical_manifest is not None:
        try:
            value = json.loads(Path(physical_manifest).read_text(encoding="utf-8"))
            report["closure6"] = {"state": "evidence_valid", **closure.validate_physical_manifest(value), "ecologyWrites": False}
        except (OSError, ValueError, TypeError, json.JSONDecodeError, KeyError):
            report["closure6"] = {"state": "evidence_invalid", "ecologyWrites": False}
    report["ok"] = (
        report["closure4"]["state"] == closure.PHASE_COHORT_READY
        and report["closure5"].get("state") == "stitched"
        and report["closure5"].get("presented") is True
        and report["closure6"]["state"] == "evidence_valid"
    )
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--world-id", required=True)
    parser.add_argument("--world-epoch", required=True, type=int)
    parser.add_argument("--physical-manifest", type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    result = inspect(args.runtime, {"worldId": args.world_id, "worldEpoch": args.world_epoch}, args.physical_manifest)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if result["ok"] or not args.strict else 1


if __name__ == "__main__":
    sys.exit(main())
