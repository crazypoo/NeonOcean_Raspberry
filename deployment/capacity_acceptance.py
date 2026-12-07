"""Read-only capacity-matrix evidence validation.

The matrix is produced by a Raspberry Pi run, but this module only validates
the bounded evidence format.  It never changes resource profiles, grants
capacity, or treats a host-side fixture as physical acceptance.
"""
import json
import math
import re
from pathlib import Path


PROFILES = ("512MiB", "1GiB", "2GiB", "4GiB")
PROFILE_POPULATIONS = {
    "512MiB": (100, 200),
    "1GiB": (100, 200, 300),
    "2GiB": (100, 200, 300, 500),
    "4GiB": (100, 200, 300, 500, 1000),
}
CAPACITY_MATRIX = tuple((profile, population)
                        for profile in PROFILES
                        for population in PROFILE_POPULATIONS[profile])
MAX_BYTES = 32 * 1024 * 1024
MAX_ROWS = len(CAPACITY_MATRIX) + 2


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _sha(value):
    _require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value), "exact commit SHA required")
    return value


def _finite_number(value, name, *, minimum=0.0, maximum=None):
    _require(type(value) in (int, float) and math.isfinite(value), f"invalid {name}")
    _require(value >= minimum, f"invalid {name}")
    if maximum is not None:
        _require(value <= maximum, f"invalid {name}")
    return value


def validate(path, commit, board, *, matrix=CAPACITY_MATRIX):
    """Validate a complete bounded capacity matrix and return a safe summary.

    A valid candidate contains one completed run for every requested profile
    and population pair.  The returned summary intentionally has
    ``releaseCertified=False``: physical temperature, throttling, media and
    operator checks remain separate acceptance gates.
    """
    path = Path(path)
    _require(path.stat().st_size <= MAX_BYTES, "capacity evidence too large")
    _require(isinstance(board, str) and 1 <= len(board.strip()) <= 200, "board required")
    expected_matrix = tuple(matrix)
    _require(expected_matrix and len(set(expected_matrix)) == len(expected_matrix), "invalid capacity matrix policy")
    _require(all(isinstance(pair, tuple) and len(pair) == 2 for pair in expected_matrix), "invalid capacity matrix policy")
    _require(all(profile in PROFILES and population in PROFILE_POPULATIONS[profile]
                 for profile, population in expected_matrix), "unsupported capacity matrix")
    expected_profiles = tuple(profile for profile in PROFILES if any(pair[0] == profile for pair in expected_matrix))

    with path.open(encoding="utf-8") as handle:
        try:
            header = json.loads(next(handle))
        except StopIteration:
            raise ValueError("capacity header missing")
        _require(isinstance(header, dict) and header.get("kind") == "header", "capacity header required")
        _require(header.get("schemaVersion") == 1, "capacity schema mismatch")
        _require(header.get("buildCommit") == _sha(commit), "capacity candidate mismatch")
        _require(header.get("board") == board, "capacity candidate mismatch")
        declared_profiles = header.get("profiles")
        declared_matrix = header.get("matrix")
        _require(declared_profiles == list(expected_profiles), "capacity profiles mismatch")
        expected_declared_matrix = {profile: [population for p, population in expected_matrix if p == profile]
                                    for profile in expected_profiles}
        _require(declared_matrix == expected_declared_matrix, "capacity matrix mismatch")

        rows = {}
        summary = None
        count = 0
        for line in handle:
            _require(len(line) <= 32768, "capacity evidence row too large")
            _require(count < MAX_ROWS, "capacity evidence has too many rows")
            row = json.loads(line)
            _require(isinstance(row, dict), "capacity evidence row invalid")
            kind = row.get("kind")
            if kind == "summary":
                _require(summary is None, "duplicate capacity summary")
                summary = row
                continue
            _require(kind == "run" and summary is None, "capacity evidence order")
            profile = row.get("profile")
            population = row.get("population")
            key = (profile, population)
            _require(profile in expected_profiles and type(population) is int and (profile, population) in expected_matrix,
                     "capacity run outside matrix")
            _require(key not in rows, "duplicate capacity run")
            _require(row.get("complete") is True and row.get("passed") is True, "capacity run incomplete")
            _require(type(row.get("samples")) is int and row["samples"] > 0, "invalid capacity samples")
            _finite_number(row.get("durationSeconds"), "capacity duration")
            _finite_number(row.get("minFPS"), "capacity minFPS")
            _finite_number(row.get("maxTemperatureTenths"), "capacity temperature", maximum=1200)
            _finite_number(row.get("maxRSSMiB"), "capacity RSS", minimum=0.001)
            _finite_number(row.get("maxCpuPercent"), "capacity CPU", maximum=1000)
            for field in ("throttled", "saveErrors", "restartCount"):
                _require(type(row.get(field)) is int and row[field] >= 0, f"invalid capacity {field}")
            _finite_number(row.get("droppedSimSeconds"), "capacity dropped simulation")
            # The final matrix is a native Raspberry deliverable.  A
            # reference/GDScript run is useful for comparison, but cannot
            # satisfy this matrix contract.
            _require(row.get("nativeBackend") == "neon_motion", "invalid capacity backend")
            rows[key] = row
            count += 1

        _require(summary is not None and summary.get("kind") == "summary", "capacity summary missing")
        expected = set(expected_matrix)
        _require(set(rows) == expected, "capacity matrix incomplete")
        _require(summary.get("passed") is True and summary.get("complete") is True, "capacity summary failed")
        _require(summary.get("runs") == count == len(expected), "capacity summary count mismatch")

    return {
        "kind": "capacity_matrix_summary",
        "schemaVersion": 1,
        "sourceCommit": commit,
        "board": board,
        "profiles": list(expected_profiles),
        "matrix": {profile: [population for p, population in expected_matrix if p == profile]
                   for profile in expected_profiles},
        "runs": count,
        "minFPS": min(row["minFPS"] for row in rows.values()),
        "maxRSSMiB": max(row["maxRSSMiB"] for row in rows.values()),
        "maxTemperatureTenths": max(row["maxTemperatureTenths"] for row in rows.values()),
        "maxThrottled": max(row["throttled"] for row in rows.values()),
        "maxSaveErrors": max(row["saveErrors"] for row in rows.values()),
        "maxRestartCount": max(row["restartCount"] for row in rows.values()),
        "evidenceClass": "capacity_candidate_unverified",
        "releaseCertified": False,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--board", required=True)
    args = parser.parse_args()
    print(json.dumps(validate(args.path, args.commit, args.board), indent=2, sort_keys=True))
