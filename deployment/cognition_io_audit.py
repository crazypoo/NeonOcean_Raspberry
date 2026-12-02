"""Offline paired SQLite cognition IO diagnostic; never opens live world DBs.

Input: detached full-world JSON snapshots, ordered by capture time.
WAL file bytes per transaction are a SQLite-level proxy, not physical
flash writes. Explicit checkpoints are diagnostic, not production cadence.
"""
import argparse
import copy
import json
import math
import tempfile
import time
from pathlib import Path

from services.neonpack import canonical, strict_json
from services.world_store import MAX_BYTES, WorldStore, validate


def measure(store, data, expected_head):
    validate(data)
    section = data.get("cognition")
    page_size = store.db.execute("PRAGMA page_size").fetchone()[0]
    before = store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    if before[0] != 0:
        raise ValueError("initial WAL checkpoint busy")
    start = time.perf_counter_ns()
    sid = store.save(data, expected_head=expected_head)
    save_ms = (time.perf_counter_ns() - start) / 1e6
    wal = Path(str(store.path) + "-wal")
    wal_bytes = wal.stat().st_size if wal.exists() else 0
    if wal_bytes < 32 or (wal_bytes - 32) % (page_size + 24):
        raise ValueError("unexpected WAL frame layout")
    frames = (wal_bytes - 32) // (page_size + 24)
    start = time.perf_counter_ns()
    loaded = store.load()
    load_ms = (time.perf_counter_ns() - start) / 1e6
    if not loaded or loaded["snapshotId"] != sid or loaded["headSnapshotId"] != sid:
        raise ValueError("saved head not restored")
    if loaded["data"].get("cognition") != section:
        raise ValueError("cognition wire mismatch")
    stored_bytes = store.db.execute("SELECT length(payload) FROM snapshots WHERE id=?", (sid,)).fetchone()[0]
    return {"snapshotId": sid, "snapshotBytes": stored_bytes,
            "cognitionBytes": len(canonical(section)) if section is not None else 0,
            "records": sum(len(rows) for rows in section["rows"].values()) if section else 0,
            "residents": len(data["world"]["creatures"]),
            "saveMs": save_ms, "loadMs": load_ms,
            "walBytes": wal_bytes, "walFrames": frames, "pageSize": page_size}


def paired_audit(snapshots, scratch_parent=None):
    if not 2 <= len(snapshots) <= 16:
        raise ValueError("requires 2 to 16 snapshots")
    if any(not isinstance(data, dict) or not isinstance(data.get("cognition"), dict) for data in snapshots):
        raise ValueError("missing cognition envelope")
    for data in snapshots:
        validate(data)
    if not any(data["cognition"]["rows"] for data in snapshots):
        raise ValueError("no cognition memory in input series")
    results = {"baseline": [], "advanced": []}
    with tempfile.TemporaryDirectory(prefix="neon-cognition-io-", dir=scratch_parent) as root:
        stores = {}
        try:
            for mode in results:
                store = WorldStore(Path(root) / mode)
                stores[mode] = store
                store.db.execute("PRAGMA wal_autocheckpoint=0")
            heads = {mode: None for mode in results}
            for index, snapshot in enumerate(snapshots):
                # Alternate measurement order to reduce systematic cache bias.
                modes = ("baseline", "advanced") if index % 2 == 0 else ("advanced", "baseline")
                for mode in modes:
                    data = copy.deepcopy(snapshot)
                    if mode == "baseline":
                        data.pop("cognition")
                    report = measure(stores[mode], data, heads[mode])
                    heads[mode] = report["snapshotId"]
                    results[mode].append(report)
        finally:
            for store in stores.values():
                store.close()
    def p95(values):
        return sorted(values)[math.ceil(len(values) * .95) - 1]
    totals = {}
    for mode, rows in results.items():
        totals[mode] = {"walBytes": sum(r["walBytes"] for r in rows),
                        "p95SaveMs": p95([r["saveMs"] for r in rows]),
                        "p95LoadMs": p95([r["loadMs"] for r in rows]),
                        "peakCognitionBytes": max(r["cognitionBytes"] for r in rows)}
    return {"kind": "paired_detached_snapshot_sqlite_io", "samples": len(snapshots),
            "rows": results, "totals": totals,
            "additionalWalBytes": totals["advanced"]["walBytes"] - totals["baseline"]["walBytes"],
            "walRatio": totals["advanced"]["walBytes"] / totals["baseline"]["walBytes"],
            "exactWireRestored": True, "physicalFlashWritesCertified": False,
            "productionCadenceCertified": False,
            "scratchParent": str(Path(scratch_parent).resolve()) if scratch_parent is not None else tempfile.gettempdir()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch-parent", type=Path, default=None, help="existing diagnostic directory on the storage being measured")
    parser.add_argument("snapshots", nargs="+", type=Path)
    args = parser.parse_args()
    if not 2 <= len(args.snapshots) <= 16:
        parser.error("requires 2 to 16 detached JSON snapshots")
    sizes = [path.stat().st_size for path in args.snapshots]
    if any(size > MAX_BYTES for size in sizes) or sum(sizes) > 64 * 1024 * 1024:
        parser.error("snapshot series exceeds diagnostic input bound")
    data = [strict_json(path.read_bytes()) for path in args.snapshots]
    print(json.dumps(paired_audit(data, args.scratch_parent), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
