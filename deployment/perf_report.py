"""Validate structured headless benchmark evidence; never treat it as graphical FPS."""
import argparse
import json
import math
from pathlib import Path

PREFIX = "NEON_PERF_REPORT "
CONFIG = ("schemaVersion", "kind", "seed", "ticks", "initialSpecies",
          "resourceHashes", "backend", "extended", "decisionInterval", "parallel", "indexedNeighborsRequested", "indexedNeighborsEnabled", "indexFixture")
METRICS = ("p50", "p95", "p99", "max")


def parse_log(log):
    rows = [line[len(PREFIX):] for line in log.splitlines() if line.startswith(PREFIX)]
    if len(rows) != 1:
        raise ValueError("expected exactly one benchmark report")
    if any("SCRIPT ERROR" in line or "Parse Error" in line or line.startswith("ERROR:")
           for line in log.splitlines()):
        raise ValueError("runtime error in benchmark log")
    return validate(json.loads(rows[0]))


def validate(report):
    if not isinstance(report, dict) or any(k not in report for k in CONFIG):
        raise ValueError("missing benchmark configuration")
    if report["schemaVersion"] != 1 or report["kind"] != "headless-tick" or report.get("passed") is not True:
        raise ValueError("invalid or failed benchmark")
    if report["seed"] != 17 or report["ticks"] != 3600:
        raise ValueError("unexpected benchmark fixture")
    species = report["initialSpecies"]
    if (not isinstance(species, dict) or not species or
            any(type(n) is not int or n <= 0 for n in species.values()) or sum(species.values()) != 100):
        raise ValueError("invalid initial population")
    hashes = report["resourceHashes"]
    if not isinstance(hashes, dict) or len(hashes) != 3 or any(
            not isinstance(h, str) or len(h) != 64 or any(c not in "0123456789abcdef" for c in h)
            for h in hashes.values()):
        raise ValueError("invalid resource hashes")
    if any(type(report[k]) is not bool for k in ("indexedNeighborsRequested", "indexedNeighborsEnabled", "indexFixture")):
        raise ValueError("invalid index capability flags")
    count = report.get("indexedNeighborTicks")
    if type(count) is not int or not 0 <= count <= report["ticks"]:
        raise ValueError("invalid index execution count")
    if (count and not (report["indexedNeighborsRequested"] and report["indexedNeighborsEnabled"])) or (report["indexFixture"] and report["indexedNeighborsRequested"] and not count):
        raise ValueError("indexed path not executed as configured")
    timings = report.get("tickUs", {})
    if not isinstance(timings, dict):
        raise ValueError("invalid timings")
    values = [timings.get(k) for k in METRICS]
    if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in values):
        raise ValueError("invalid tick percentiles")
    if values != sorted(values):
        raise ValueError("unordered tick percentiles")
    elapsed = report.get("elapsedMs")
    if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed <= 0:
        raise ValueError("invalid elapsed time")
    return report


def compare(baseline, candidate, max_regression_percent=10.0):
    validate(baseline)
    validate(candidate)
    if not math.isfinite(max_regression_percent) or max_regression_percent < 0:
        raise ValueError("invalid regression threshold")
    mismatches = [k for k in CONFIG if baseline[k] != candidate[k]]
    if mismatches:
        raise ValueError("incomparable fixture: " + ", ".join(mismatches))
    changes = {k: 100 * (candidate["tickUs"][k] / baseline["tickUs"][k] - 1)
               for k in ("p50", "p95", "p99")}
    return {"changesPercent": changes, "thresholdPercent": max_regression_percent,
            "passed": all(v <= max_regression_percent for v in changes.values())}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--baseline", type=Path)
    p.add_argument("--max-regression-percent", type=float, default=10.0)
    args = p.parse_args()
    try:
        report = parse_log(args.log.read_text())
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        if args.baseline:
            result = compare(json.loads(args.baseline.read_text()), report, args.max_regression_percent)
            print(json.dumps(result, sort_keys=True))
            return 0 if result["passed"] else 1
        print("Headless report validated; no relative performance claim without comparable baseline.")
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        p.exit(2, f"Invalid performance evidence: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
