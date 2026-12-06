import tempfile
import uuid
import unittest
from pathlib import Path

from services.science import Science


class ScienceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.science = Science(self.root)
        self.owner = "ios-owner"

    def mutate(self, command):
        return self.science.command(command, owner=self.owner)

    def test_license_gate_evidence_candidate_review_and_idempotency(self):
        register = {
            "op": "science_source_register", "sourceId": "noaa_fisheries",
            "url": "https://www.fisheries.noaa.gov/", "license": "Public-Domain",
            "accessMode": "cache_redistribute", "version": "2026-12",
            "requestId": str(uuid.uuid4()), "revision": 0,
        }
        first = self.mutate(register)
        self.assertEqual(first["revision"], 1)
        replay = self.mutate(register)
        self.assertEqual(replay, first)
        evidence = {
            "op": "science_evidence_stage", "sourceId": "noaa_fisheries",
            "speciesId": "orca", "kind": "behavior",
            "statement": "Orcas use coordinated hunting in documented populations.",
            "confidence": 0.82, "metadata": {"year": 2024, "scope": "population"},
            "requestId": str(uuid.uuid4()), "revision": 1,
        }
        evidence_result = self.mutate(evidence)
        candidate_id = str(uuid.uuid4())
        candidate = {
            "op": "science_candidate_stage", "candidateId": candidate_id,
            "speciesId": "orca", "evidenceIds": [evidence_result["evidenceId"]],
            "payload": {"behaviorTemplate": "cooperative_hunt", "ecologyWrites": False},
            "requestId": str(uuid.uuid4()), "revision": 2,
        }
        staged = self.mutate(candidate)
        self.assertEqual(staged["status"], "pending")
        review = {
            "op": "science_candidate_review", "candidateId": candidate_id,
            "decision": "approved", "reason": "reviewed against the cited source",
            "requestId": str(uuid.uuid4()), "revision": 3,
        }
        approved = self.mutate(review)
        self.assertEqual(approved["status"], "approved")
        result = self.science.command({"op": "science_candidates", "speciesId": "orca", "status": "approved"})
        self.assertEqual(len(result["candidates"]), 1)
        self.assertFalse(result["ecologyWrites"])
        self.assertEqual(self.science.status()["approvedCandidates"], 1)
        self.assertEqual(self.science.status()["sciencePack"]["state"], "uninstalled")

    def test_license_and_ecology_write_guards(self):
        with self.assertRaisesRegex(ValueError, "licence"):
            self.mutate({
                "op": "science_source_register", "sourceId": "restricted",
                "url": "https://example.com/source", "license": "CC-BY-NC-4.0",
                "accessMode": "cache_redistribute", "version": "1",
                "requestId": str(uuid.uuid4()), "revision": 0,
            })
        register = {
            "op": "science_source_register", "sourceId": "itis",
            "url": "https://www.itis.gov/", "license": "CC0-1.0",
            "accessMode": "query_only", "version": "1",
            "requestId": str(uuid.uuid4()), "revision": 0,
        }
        self.mutate(register)
        evidence = self.mutate({
            "op": "science_evidence_stage", "sourceId": "itis", "speciesId": "orca",
            "kind": "taxonomy", "statement": "Orcinus orca is a stable taxon identifier.",
            "confidence": 1, "metadata": {}, "requestId": str(uuid.uuid4()), "revision": 1,
        })
        with self.assertRaisesRegex(ValueError, "candidate payload"):
            self.mutate({
                "op": "science_candidate_stage", "candidateId": str(uuid.uuid4()),
                "speciesId": "orca", "evidenceIds": [evidence["evidenceId"]],
                "payload": {"ecologyWrites": True}, "requestId": str(uuid.uuid4()), "revision": 2,
            })
        self.mutate({
            "op": "science_source_revoke", "sourceId": "itis", "reason": "source policy changed",
            "requestId": str(uuid.uuid4()), "revision": 2,
        })
        with self.assertRaisesRegex(ValueError, "source unavailable"):
            self.mutate({
                "op": "science_evidence_stage", "sourceId": "itis", "speciesId": "orca",
                "kind": "taxonomy", "statement": "new statement", "confidence": 0.5,
                "metadata": {}, "requestId": str(uuid.uuid4()), "revision": 3,
            })

    def test_science_database_symlink_is_rejected(self):
        target = self.root / "outside.sqlite3"
        target.write_bytes(b"not a science database")
        (self.root / "science.sqlite3").symlink_to(target)
        with self.assertRaisesRegex(ValueError, "science database"):
            self.science.status()

