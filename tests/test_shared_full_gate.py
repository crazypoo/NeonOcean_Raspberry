import json
import tempfile
import unittest
from pathlib import Path

from services import shared_closure46, shared_full_gate


ROOT = Path(__file__).resolve().parents[1]
PROGRESS = ROOT / "docs" / "NEON_SHARED_001_100_PROGRESS.md"


def valid_manifest():
    return {
        "version": 1,
        "raspberryCommit": "1" * 40,
        "iosCommit": "2" * 40,
        "nodes": [
            {"id": "pi-primary", "board": "Raspberry Pi 4B", "role": "primary"},
            {"id": "pi-peer", "board": "Raspberry Pi 4B", "role": "peer"},
        ],
        "durationHours": 72,
        "checks": {name: True for name in shared_closure46.PHYSICAL_CHECKS},
        "software": {name: True for name in shared_closure46.SOFTWARE_CHECKS},
    }


class SharedFullGateTests(unittest.TestCase):
    def test_canonical_ledger_has_exactly_100_tasks(self):
        states, source = shared_full_gate.read_progress(PROGRESS)
        self.assertEqual(set(states), set(range(1, 101)))
        self.assertEqual(source["path"], str(PROGRESS))
        self.assertEqual(shared_full_gate.counts(states), {"V": 40, "I": 0, "P": 59, "O": 1})
        self.assertEqual(shared_full_gate.score(states)["weightedPoints"], 69.5)

    def test_six_closures_cover_each_task_once(self):
        ranges = []
        for _, _, start, end in shared_full_gate.CLOSURES:
            ranges.extend(range(start, end + 1))
        self.assertEqual(ranges, list(range(1, 101)))
        result = shared_full_gate.report(PROGRESS)
        self.assertEqual(len(result["closures"]), 6)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["blockingTaskIds"][0], 9)
        self.assertIn(80, result["blockingTaskIds"])

    def test_release_evidence_is_independent_from_task_grades(self):
        evidence = {
            "version": 1,
            "ci": True,
            "godot": True,
            "native": True,
            "ios": True,
            "sqlite": True,
            "physicalManifest": valid_manifest(),
        }
        result = shared_full_gate.report(PROGRESS, evidence=evidence)
        self.assertTrue(result["release"]["accepted"])
        self.assertFalse(result["accepted"])
        self.assertFalse(result["ecologyWrites"])

    def test_strict_evidence_requires_exact_booleans_and_manifest(self):
        evidence = {
            "version": 1,
            "ci": True,
            "godot": True,
            "native": True,
            "ios": True,
            "sqlite": True,
            "physicalManifest": valid_manifest(),
        }
        self.assertEqual(shared_full_gate.validate_evidence(evidence)["version"], 1)
        with self.assertRaises(ValueError):
            shared_full_gate.validate_evidence({**evidence, "ios": "passed"})
        with self.assertRaises(ValueError):
            shared_full_gate.validate_evidence({**evidence, "physicalManifest": None, "sqlite": 1})

    def test_report_and_cli_inputs_are_read_only(self):
        with tempfile.TemporaryDirectory() as temp:
            evidence_path = Path(temp) / "evidence.json"
            evidence_path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "ci": True,
                        "godot": True,
                        "native": True,
                        "ios": True,
                        "sqlite": True,
                        "physicalManifest": valid_manifest(),
                    }
                ),
                encoding="utf-8",
            )
            before = evidence_path.read_bytes()
            evidence = shared_full_gate.load_evidence(evidence_path)
            shared_full_gate.report(PROGRESS, evidence=evidence)
            self.assertEqual(evidence_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
