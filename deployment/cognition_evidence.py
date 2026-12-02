"""Validate matched cognition evidence; never certify hardware or full-motion soak."""
import argparse
import hashlib
import json
import math
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integer(value, minimum=0):
    return type(value) is int and value >= minimum


def metric(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def summarize(root, head, ticks, days):
    root = Path(root)
    require(120 <= ticks <= 108000 and days in (0, 1, 7, 30), "invalid run configuration")
    boundaries = ("open",) if days == 0 else ("open", "semi_open", "closed")
    runs = {}
    for mode in ("baseline", "advanced"):
        directory = root / mode
        require((directory / "device-before.log").read_text().splitlines()[0] == head,
                mode + ": checkout mismatch")
        rows = {}
        for log in sorted(directory.glob("*.log")):
            for line in log.read_text().splitlines():
                if not line.startswith("MICRO_ACCEPTANCE "):
                    continue
                row = json.loads(line[len("MICRO_ACCEPTANCE "):])
                boundary = row["boundary"]
                require(boundary in boundaries and boundary not in rows and log.stem == boundary,
                        mode + ": unexpected or duplicate boundary")
                require(row["passed"] is True and row["cognition"]["enabled"] is (mode == "advanced"),
                        mode + ": run failed or wrong mode")
                require(row["initialResidents"] == 80 and
                        row["requestedTicks"] == ticks and row["completedTicks"] == ticks and
                        row["requestedReducedDays"] == days and row["completedReducedDays"] == days,
                        mode + ": incomplete run")
                require(all(metric(row[k]) for k in ("p95Us", "peakGodotMemoryBytes", "maxResidual")),
                        mode + ": invalid metrics")
                require(integer(row["ioExportSamples"]), mode + ": invalid IO sample count")
                cognitive = row["cognition"]
                # One audit at frame zero, every 60 frames, and the final frame.
                expected_samples = (ticks - 1) // 60 + 1 + int((ticks - 1) % 60 != 0)
                require(integer(cognitive["memoryAuditSamples"]) and
                        cognitive["memoryAuditSamples"] == expected_samples,
                        mode + ": incomplete full-tick memory samples")
                require(integer(cognitive["peakRecordsPerResident"]) and
                        cognitive["peakRecordsPerResident"] <= 8 and
                        integer(cognitive["peakOrphanRecords"]) and cognitive["peakOrphanRecords"] == 0 and
                        integer(cognitive["peakExpiredRecords"]) and cognitive["peakExpiredRecords"] == 0,
                        mode + ": full-tick memory invariant failed")
                require(row["physicalRenderCertified"] is False and
                        (ticks < 360 or row["transportExecuted"] is True),
                        mode + ": invalid transport or render evidence")
                require(mode != "baseline" or
                        (cognitive["peakRecords"] == 0 and row["ioExportSamples"] == 0),
                        mode + ": baseline accumulated cognition or exported IO")
                soak = row["socialSoak"]
                require(soak["cadence"] == "reduced_ecology_only" and
                        soak["fullMotionCertified"] is False and
                        soak["hourlyChecks"] == days * 24 and
                        soak["cognitionMemoryChecks"] == days * 24 and
                        [d["day"] for d in soak["daily"]] == list(range(1, days + 1)),
                        mode + ": incomplete reduced-cadence evidence")
                for day in soak["daily"]:
                    memory = day["cognitionMemory"]
                    require(memory["valid"] is True and memory["orphanRecords"] == 0 and
                            memory["expiredRecords"] == 0, mode + ": daily memory invariant failed")
                rows[boundary] = row
        require(set(rows) == set(boundaries), mode + ": missing boundary reports")
        runs[mode] = rows
    comparisons = []
    for boundary in boundaries:
        a, b = (runs[mode][boundary] for mode in ("baseline", "advanced"))
        digest = hashlib.sha256((root / "openings" / (boundary + ".json")).read_bytes()).hexdigest()
        require(a["openingSHA256"] == digest == b["openingSHA256"] and
                all(a[k] == b[k] for k in ("backend", "orcaPopulationPolicy", "openingOrcaModels")),
                boundary + ": opening or run configuration mismatch")
        # Snapshot export allocates and writes only in the advanced run.
        # Do not publish apparently comparable timing or memory deltas.
        comparable = a["ioExportSamples"] == b["ioExportSamples"] == 0
        comparisons.append({
            "boundary": boundary, "openingSHA256": digest,
            "performanceComparable": comparable,
            "p95DeltaUs": b["p95Us"] - a["p95Us"] if comparable else None,
            "peakMemoryDeltaBytes": b["peakGodotMemoryBytes"] - a["peakGodotMemoryBytes"] if comparable else None,
            "note": "single headless pair, not statistical certification" if comparable else
                    "snapshot export changes allocation and scheduling; deltas withheld",
        })
    return {"checkout": head, "runs": {k: [v[b] for b in boundaries] for k, v in runs.items()},
            "matchedOpening": True, "comparisons": comparisons,
            "physical200Certified": False, "fullMotionSoakCertified": False,
            "note": "80-resident matched opening comparison; wall-clock planner budgets and later UUID creation can diverge; not deterministic replay"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root")
    p.add_argument("head")
    p.add_argument("ticks", type=int)
    p.add_argument("days", type=int)
    args = p.parse_args()
    print(json.dumps(summarize(args.root, args.head, args.ticks, args.days), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
