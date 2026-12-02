"""Synthetic report-validation tests, not a simulation or Pi benchmark."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from deployment.cognition_evidence import summarize


class CognitionEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "openings").mkdir()
        for mode in ("baseline", "advanced"):
            (self.root / mode).mkdir()
            (self.root / mode / "device-before.log").write_text("test-head\naarch64\n")
        self.rows = {}

    def populate(self, days=0):
        for boundary in ("open",) if days == 0 else ("open", "semi_open", "closed"):
            raw = boundary.encode()
            (self.root / "openings" / (boundary + ".json")).write_bytes(raw)
            for mode in ("baseline", "advanced"):
                self.rows[mode, boundary] = {
                    "boundary": boundary, "passed": True, "initialResidents": 80,
                    "requestedTicks": 120, "completedTicks": 120,
                    "requestedReducedDays": days, "completedReducedDays": days,
                    "backend": "native", "orcaPopulationPolicy": "unspecified", "openingOrcaModels": {},
                    "openingSHA256": hashlib.sha256(raw).hexdigest(),
                    "p95Us": 100 if mode == "baseline" else 120, "peakGodotMemoryBytes": 1000,
                    "maxResidual": 0, "ioExportSamples": 0,
                    "physicalRenderCertified": False, "transportExecuted": False,
                    "cognition": {"enabled": mode == "advanced", "memoryAuditSamples": 3,
                                  "peakRecordsPerResident": 0, "peakOrphanRecords": 0,
                                  "peakExpiredRecords": 0, "peakRecords": 0},
                    "socialSoak": {"cadence": "reduced_ecology_only", "fullMotionCertified": False,
                                   "hourlyChecks": days * 24, "cognitionMemoryChecks": days * 24,
                                   "daily": [{"day": i, "cognitionMemory": {"valid": True,
                                              "orphanRecords": 0, "expiredRecords": 0}}
                                             for i in range(1, days + 1)]},
                }
        self.write()

    def write(self):
        for (mode, boundary), row in self.rows.items():
            (self.root / mode / (boundary + ".log")).write_text("MICRO_ACCEPTANCE " + json.dumps(row) + "\n")

    def test_pair_and_asymmetric_export(self):
        self.populate()
        report = summarize(self.root, "test-head", 120, 0)
        self.assertEqual(report["comparisons"][0]["p95DeltaUs"], 20)
        self.assertFalse(report["physical200Certified"])
        self.rows["advanced", "open"]["ioExportSamples"] = 2
        self.write()
        item = summarize(self.root, "test-head", 120, 0)["comparisons"][0]
        self.assertFalse(item["performanceComparable"])
        self.assertIsNone(item["p95DeltaUs"])
        self.assertIsNone(item["peakMemoryDeltaBytes"])

    def test_incomplete_and_wrong_checkout_reject(self):
        self.populate()
        self.rows["advanced", "open"]["completedTicks"] = 119
        self.write()
        with self.assertRaisesRegex(ValueError, "incomplete run"):
            summarize(self.root, "test-head", 120, 0)
        self.rows["advanced", "open"]["completedTicks"] = 120
        self.write()
        with self.assertRaisesRegex(ValueError, "checkout mismatch"):
            summarize(self.root, "different-head", 120, 0)

    def test_reduced_evidence_requires_all_boundaries_and_days(self):
        self.populate(1)
        report = summarize(self.root, "test-head", 120, 1)
        self.assertEqual(len(report["comparisons"]), 3)
        self.assertFalse(report["fullMotionSoakCertified"])
        self.rows["advanced", "open"]["socialSoak"]["daily"][0]["cognitionMemory"]["orphanRecords"] = 1
        self.write()
        with self.assertRaisesRegex(ValueError, "daily memory invariant"):
            summarize(self.root, "test-head", 120, 1)
        self.rows["advanced", "open"]["socialSoak"]["daily"][0]["cognitionMemory"]["orphanRecords"] = 0
        self.write()
        (self.root / "baseline" / "closed.log").unlink()
        with self.assertRaisesRegex(ValueError, "missing boundary"):
            summarize(self.root, "test-head", 120, 1)

    def test_changed_opening_reject(self):
        self.populate()
        (self.root / "openings" / "open.json").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "opening or run configuration mismatch"):
            summarize(self.root, "test-head", 120, 0)

    def test_exact_full_tick_audit_and_baseline_isolation(self):
        self.populate()
        row = self.rows["advanced", "open"]["cognition"]
        for field, value, reason in (("memoryAuditSamples", 2, "incomplete full-tick"),
                                     ("peakOrphanRecords", 1, "full-tick memory invariant"),
                                     ("peakExpiredRecords", 1, "full-tick memory invariant"),
                                     ("peakRecordsPerResident", 9, "full-tick memory invariant")):
            with self.subTest(field=field):
                old = row[field]
                row[field] = value
                self.write()
                with self.assertRaisesRegex(ValueError, reason):
                    summarize(self.root, "test-head", 120, 0)
                row[field] = old
        self.rows["baseline", "open"]["cognition"]["peakRecords"] = 1
        self.write()
        with self.assertRaisesRegex(ValueError, "baseline accumulated cognition"):
            summarize(self.root, "test-head", 120, 0)
