import copy
import json
import tempfile
import unittest
from pathlib import Path

from deployment.capacity_acceptance import CAPACITY_MATRIX, PROFILES, PROFILE_POPULATIONS, validate


def matrix_rows(commit="a" * 40, board="Pi4"):
    rows = [{"kind": "header", "schemaVersion": 1, "buildCommit": commit,
             "board": board, "profiles": list(PROFILES),
             "matrix": {profile: list(PROFILE_POPULATIONS[profile]) for profile in PROFILES}}]
    for profile, population in CAPACITY_MATRIX:
        rows.append({"kind": "run", "profile": profile, "population": population,
                     "complete": True, "passed": True, "samples": 120,
                     "durationSeconds": 7200, "minFPS": 27.0,
                     "maxTemperatureTenths": 823, "maxRSSMiB": 330,
                     "maxCpuPercent": 190.0, "throttled": 0, "saveErrors": 0,
                     "restartCount": 0, "droppedSimSeconds": 0.0,
                     "nativeBackend": "neon_motion"})
    rows.append({"kind": "summary", "complete": True, "passed": True, "runs": len(CAPACITY_MATRIX)})
    return rows


class CapacityAcceptanceTests(unittest.TestCase):
    def write(self, rows):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "capacity.jsonl"
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
        return path

    def test_complete_matrix_returns_candidate_only(self):
        result = validate(self.write(matrix_rows()), "a" * 40, "Pi4")
        self.assertEqual(result["runs"], len(CAPACITY_MATRIX))
        self.assertEqual(result["profiles"], list(PROFILES))
        self.assertEqual(result["matrix"]["512MiB"], [100, 200])
        self.assertEqual(result["matrix"]["4GiB"], [100, 200, 300, 500, 1000])
        self.assertFalse(result["releaseCertified"])
        self.assertEqual(result["evidenceClass"], "capacity_candidate_unverified")

    def test_missing_duplicate_and_failed_runs_fail_closed(self):
        rows = matrix_rows()
        with self.assertRaisesRegex(ValueError, "matrix incomplete"):
            validate(self.write(rows[:-2] + [rows[-1]]), "a" * 40, "Pi4")
        duplicate = matrix_rows()
        duplicate.insert(-1, copy.deepcopy(duplicate[1]))
        with self.assertRaisesRegex(ValueError, "duplicate capacity run"):
            validate(self.write(duplicate), "a" * 40, "Pi4")
        failed = matrix_rows()
        failed[1]["passed"] = False
        with self.assertRaisesRegex(ValueError, "run incomplete"):
            validate(self.write(failed), "a" * 40, "Pi4")

    def test_identity_bounds_and_metric_fences(self):
        rows = matrix_rows()
        rows[0]["buildCommit"] = "b" * 40
        with self.assertRaisesRegex(ValueError, "candidate mismatch"):
            validate(self.write(rows), "a" * 40, "Pi4")
        rows = matrix_rows()
        rows[1]["maxTemperatureTenths"] = 1201
        with self.assertRaisesRegex(ValueError, "capacity temperature"):
            validate(self.write(rows), "a" * 40, "Pi4")
        rows = matrix_rows()
        rows[1]["nativeBackend"] = "fake"
        with self.assertRaisesRegex(ValueError, "backend"):
            validate(self.write(rows), "a" * 40, "Pi4")
        rows = matrix_rows()
        rows[0]["matrix"]["4GiB"] = [100, 200]
        with self.assertRaisesRegex(ValueError, "matrix mismatch"):
            validate(self.write(rows), "a" * 40, "Pi4")


if __name__ == "__main__":
    unittest.main()
