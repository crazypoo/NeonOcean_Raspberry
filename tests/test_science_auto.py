import json
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path

from services.science_auto import (
    Response,
    SafeFetcher,
    ScienceAuto,
    SOURCE_CATALOG,
    _normalise_record,
    _safe_url,
    _validate_rule,
    _behaviour_rule,
    _behaviour_semantics,
)
from services.mesh import Mesh
from services.science_pack import verify_pack


class ScienceAutoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.now = [1_800_000_000.0]
        self.auto = ScienceAuto(self.root, clock=lambda: self.now[0])

    @staticmethod
    def _paper_rows(count=2, license_name="CC-BY-4.0"):
        return [
            {
                "pmcid": "PMC" + str(i),
                "title": "Cooperative hunting behaviour in Orcinus orca",
                "abstractText": "Observed cooperative hunting in a pod.",
                "isOpenAccess": "Y",
                "license": license_name,
                "authorString": "A. Author",
                "doi": "10.1000/example-" + str(i),
            }
            for i in range(count)
        ]

    def transport(self, policy, url, headers, etag, last_modified):
        if policy["sourceId"] == "europe_pmc":
            body = {"resultList": {"result": self._paper_rows()}}
        else:
            body = {}
        return Response(200, {"etag": "etag-v1", "last-modified": "yesterday"}, json.dumps(body).encode(), url)

    def test_catalog_is_idempotent_and_exposes_blocked_conditions(self):
        status = self.auto.status()
        self.assertEqual(status["configuredSources"], 7)
        self.assertEqual(status["registeredSources"], 5)
        source_ids = {row["sourceId"] for row in self.auto.sources()["sources"]}
        self.assertEqual(source_ids, {row["sourceId"] for row in SOURCE_CATALOG})
        self.assertFalse(next(row for row in self.auto.sources()["sources"] if row["sourceId"] == "worms")["enabled"])
        self.auto = ScienceAuto(self.root, clock=lambda: self.now[0])
        self.assertEqual(self.auto.status()["configuredSources"], 7)

    def test_success_projects_evidence_and_bounded_candidate(self):
        result = self.auto.run_once(transport=self.transport, max_sources=1)
        self.assertEqual(result["processed"][0]["status"], "success")
        self.assertEqual(result["processed"][0]["accepted"], 2)
        self.assertEqual(result["projection"]["evidence"], 2)
        self.assertEqual(self.auto.status()["eligibleRecords"], 2)
        candidate = self.auto.candidates()["candidates"][0]
        self.assertEqual(candidate["state"], "active")
        self.assertEqual(candidate["activation_state"], "active")
        self.assertFalse(candidate["validation"]["simulation"]["worldWrites"])
        from services.science import Science
        science = Science(self.root).status()
        self.assertEqual(science["evidence"], 2)
        self.assertEqual(science["approvedCandidates"], 1)
        self.assertFalse(science["ecologyWrites"])

    def test_unknown_or_restricted_license_is_quarantined(self):
        def transport(policy, url, headers, etag, last_modified):
            row = self._paper_rows(1, "CC-BY-NC-4.0")[0]
            return Response(200, {}, json.dumps({"resultList": {"result": [row]}}).encode(), url)

        result = self.auto.run_once(transport=transport, max_sources=1)
        self.assertEqual(result["processed"][0]["rejected"], 1)
        self.assertEqual(self.auto.status()["quarantinedRecords"], 1)
        self.assertEqual(self.auto.knowledge()["total"], 0)

    def test_resource_gate_and_pause_are_fail_closed(self):
        deferred = self.auto.run_once(resource={"level": 2, "stale": False}, transport=self.transport)
        self.assertEqual(deferred["reason"], "resourceDeferred")
        self.auto.set_paused(True, reason="test")
        paused = self.auto.run_once(transport=self.transport)
        self.assertEqual(paused["state"], "paused")

    def test_retry_after_does_not_advance_cursor(self):
        def transport(policy, url, headers, etag, last_modified):
            return Response(429, {"retry-after": "120"}, b"", url)

        result = self.auto.run_once(transport=transport, max_sources=1)
        self.assertEqual(result["processed"][0]["reason"], "rateLimited")
        db = self.auto._db()
        try:
            row = db.execute("SELECT cursor,attempts,next_attempt FROM science_auto_cursors WHERE source_id='europe_pmc'").fetchone()
            self.assertIsNone(row[0])
            self.assertEqual(row[1], 1)
            self.assertGreaterEqual(row[2], self.now[0] + 120)
        finally:
            db.close()

    def test_source_pause_resume_and_record_withdrawal(self):
        self.auto.run_once(transport=self.transport, max_sources=1)
        record_id = self.auto.knowledge()["entries"][0]["record_id"]
        self.auto.set_source_state("europe_pmc", enabled=False, owner="owner")
        self.assertFalse(next(row for row in self.auto.sources()["sources"] if row["sourceId"] == "europe_pmc")["enabled"])
        self.auto.set_source_state("europe_pmc", enabled=True, owner="owner")
        withdrawn = self.auto.withdraw_record(record_id, "source correction", owner="owner")
        self.assertTrue(withdrawn["withdrawn"])
        self.assertEqual(self.auto.status()["eligibleRecords"], 1)
        self.assertEqual(self.auto.rules()["active"], [])

    def test_safe_url_rejects_private_and_wrong_domain(self):
        public = lambda host, port, type=None: [(None, None, None, None, ("93.184.216.34", port))]
        self.assertEqual(_safe_url("https://api.obis.org/v3/occurrence", ["api.obis.org"], public), "https://api.obis.org/v3/occurrence")
        with self.assertRaisesRegex(ValueError, "private"):
            _safe_url("https://api.obis.org/v3/occurrence", ["api.obis.org"], lambda *a, **k: [(None, None, None, None, ("127.0.0.1", 443))])
        with self.assertRaisesRegex(ValueError, "domain"):
            _safe_url("https://example.com/", ["api.obis.org"], public)

    def test_safe_fetcher_rejects_untrusted_redirect(self):
        class Fake:
            def open(self, request, timeout):
                from urllib.error import HTTPError
                raise HTTPError(request.full_url, 302, "redirect", {"Location": "https://127.0.0.1/private"}, None)

        policy = next(row for row in SOURCE_CATALOG if row["sourceId"] == "obis")
        resolver = lambda host, port, type=None: [(None, None, None, None, ("93.184.216.34", port))]
        with self.assertRaisesRegex(ValueError, "domain"):
            SafeFetcher(policy, opener=Fake(), resolver=resolver).fetch(policy["endpoint"])

    def test_pack_build_contains_rights_audit_and_is_verifiable(self):
        self.auto.run_once(transport=self.transport, max_sources=1)
        # Europe PMC is query-only and therefore intentionally excluded from a
        # redistribution pack.  Add one explicit redistributable record using
        # the same deterministic rights path to exercise the pack builder.
        db = self.auto._db()
        try:
            db.execute("UPDATE science_auto_rights SET distribution_allowed=1,status='accepted' WHERE distribution_allowed=0")
            db.commit()
        finally:
            db.close()
        private = self.root / "private.pem"
        public = self.root / "public.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(private)], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)], check=True, capture_output=True)
        pack = self.root / "packs" / "auto.sciencepack"
        built = self.auto.build_pack(pack, private, "1.0.0")
        self.assertEqual(built["sequence"], 1)
        verified = verify_pack(pack, public)
        self.assertEqual(verified["audit"]["sequence"], 1)
        self.assertTrue(verified["audit"]["rightsDigest"])

    def test_peer_pack_is_verified_cached_and_installed_with_revision_fences(self):
        self.auto.run_once(transport=self.transport, max_sources=1)
        db = self.auto._db()
        try:
            db.execute("UPDATE science_auto_rights SET distribution_allowed=1,status='accepted' WHERE distribution_allowed=0")
            db.commit()
        finally:
            db.close()
        private = self.root / "private.pem"
        public = self.root / "public.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(private)], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)], check=True, capture_output=True)
        pack = self.root / "peer.sciencepack"
        self.auto.build_pack(pack, private, "1.0.0")
        staged = self.auto.stage_peer_pack(pack, public, owner="peer-owner", mesh_revision=Mesh(self.root).read()["revision"], registry_revision=0, request_id=str(uuid.uuid4()))
        self.assertTrue(staged["cached"]["cached"])
        self.assertEqual(staged["installed"]["state"], "active")
        self.assertEqual(self.auto.sync_status()["content"][0]["state"], "installed")

    def test_it_is_adapter_normalises_taxonomy_and_missing_rights_isolation(self):
        policy = next(row for row in SOURCE_CATALOG if row["sourceId"] == "itis")
        record = _normalise_record(policy, {"tsn": "123", "sciName": "Orcinus orca", "commonName": "orca"}, ["orca"])
        self.assertEqual(record["speciesId"], "orca")
        self.assertEqual(record["kind"], "taxonomy")
        self.assertEqual(record["license"], "CC0-1.0")

    def test_measurements_quality_and_retraction_are_canonicalised(self):
        policy = next(row for row in SOURCE_CATALOG if row["sourceId"] == "obis")
        record = _normalise_record(policy, {
            "recordId": "obs-1", "speciesId": "orca", "scientificName": "Orcinus orca",
            "depth": 10, "depthUnit": "ft", "temperature": 50, "temperatureUnit": "F",
            "salinity": 35, "salinityUnit": "PSU", "oxygen": 1, "oxygenUnit": "mmol/L",
            "license": "CC-BY-4.0", "peerReviewed": True, "studyType": "observation",
            "contradicts": True, "isRetracted": True, "datasetKey": "dataset-a",
        }, ["orca"])
        self.assertAlmostEqual(record["metadata"]["depthMeters"], 3.048, places=4)
        self.assertAlmostEqual(record["metadata"]["temperatureC"], 10.0, places=4)
        self.assertAlmostEqual(record["metadata"]["oxygenMgL"], 32.0, places=4)
        self.assertEqual(record["metadata"]["evidencePolarity"], "contradict")
        self.assertEqual(record["metadata"]["researchQuality"], "withdrawn")
        validation = _validate_rule("cooperative_hunt", {"strength": 0.2, "range": 0.5}, [{
            "independentGroup": "a", "confidence": 0.9, "metadata": record["metadata"],
        }, {"independentGroup": "b", "confidence": 0.9, "metadata": {"evidencePolarity": "support", "researchQuality": "peer_reviewed"}},])
        self.assertIn("evidenceConflict", validation["reasons"])
        self.assertIn("evidenceWithdrawn", validation["reasons"])

    def test_taxonomy_conflict_is_quarantined_without_merging(self):
        policy = next(row for row in SOURCE_CATALOG if row["sourceId"] == "europe_pmc")
        first = _normalise_record(policy, {"pmcid": "PMC-first", "speciesId": "orca", "scientificName": "Orcinus orca", "title": "Cooperative hunting", "abstractText": "Cooperative hunting behaviour.", "license": "CC-BY-4.0", "doi": "10.1000/first"}, ["orca"])
        second = _normalise_record(policy, {"pmcid": "PMC-second", "speciesId": "orca", "scientificName": "Unverified orca taxon", "title": "Cooperative hunting", "abstractText": "Cooperative hunting behaviour.", "license": "CC-BY-4.0", "doi": "10.1000/second"}, ["orca"])
        db = self.auto._db()
        try:
            self.assertTrue(self.auto._record(db, first, self.now[0])[0])
            self.assertFalse(self.auto._record(db, second, self.now[0])[0])
            row = db.execute("SELECT record_state,quarantine_reason FROM science_auto_records WHERE record_id=?", (second["recordId"],)).fetchone()
            self.assertEqual(row[0], "quarantine")
            self.assertIn("taxonomyConflict", row[1])
            taxon = db.execute("SELECT conflict FROM science_auto_taxon WHERE external_id=?", ("PMC-second",)).fetchone()
            self.assertIn("taxonomyConflict", taxon[0])
        finally:
            db.close()

    def test_policy_refresh_and_candidate_rollback_are_owner_fenced(self):
        self.auto.run_once(transport=self.transport, max_sources=1)
        candidate_id = self.auto.candidates()["candidates"][0]["candidate_id"]
        rolled = self.auto.command({"op": "science_auto_candidate_rollback", "candidateId": candidate_id}, owner="owner")
        self.assertEqual(rolled["state"], "rolled_back")
        self.assertEqual(self.auto.candidates()["candidates"][0]["state"], "approved")
        refreshed = self.auto.command({"op": "science_auto_source_policy_refresh", "sourceId": "europe_pmc", "policyVersion": "2026-12-06"}, owner="owner")
        self.assertEqual(refreshed["policyVersion"], "2026-12-06")
        with self.assertRaises(ValueError):
            self.auto.command({"op": "science_auto_source_policy_refresh", "sourceId": "europe_pmc", "policyVersion": "forged"}, owner="owner")

    def test_expired_policy_is_fail_closed_until_bundled_refresh(self):
        self.now[0] += 8 * 24 * 60 * 60
        result = self.auto.run_once(transport=self.transport, max_sources=1)
        self.assertEqual(result["processed"], [])
        source = next(row for row in self.auto.sources()["sources"] if row["sourceId"] == "europe_pmc")
        self.assertEqual(source["policyState"], "review_required")
        with self.assertRaisesRegex(ValueError, "review required"):
            self.auto.set_source_state("europe_pmc", enabled=True, owner="owner")
        self.auto.refresh_source_policy("europe_pmc", "2026-12-06", owner="owner")
        source = next(row for row in self.auto.sources()["sources"] if row["sourceId"] == "europe_pmc")
        self.assertEqual(source["policyState"], "enabled")

    def test_behaviour_semantics_reject_negation_and_keep_context(self):
        contradictory = {"statement": "No cooperative hunting was observed in this group.", "speciesId": "orca", "metadata": {"evidencePolarity": "support"}}
        self.assertIsNone(_behaviour_rule(contradictory))
        positive = {"statement": "Juvenile orcas learn cooperative hunting in a pod.", "speciesId": "orca", "metadata": {"scientificName": "Orcinus orca", "lifeStage": "juvenile", "depthMeters": 24.0, "evidencePolarity": "support"}}
        semantics = _behaviour_semantics(positive)
        self.assertEqual(semantics["ruleType"], "cooperative_hunt")
        self.assertEqual(semantics["subject"], "Orcinus orca")
        self.assertEqual(semantics["context"]["depthMeters"], 24.0)
        self.assertIsNotNone(_behaviour_rule(positive))

    def test_knowledge_cursor_pages_without_duplicates(self):
        self.auto.run_once(transport=self.transport, max_sources=1)
        first = self.auto.knowledge(limit=1)
        self.assertEqual(first["total"], 1)
        self.assertTrue(first["nextCursor"])
        second = self.auto.knowledge(limit=1, cursor=first["nextCursor"])
        self.assertEqual(second["total"], 1)
        self.assertNotEqual(first["entries"][0]["record_id"], second["entries"][0]["record_id"])
        self.assertIsNone(second["nextCursor"])
        with self.assertRaises(ValueError):
            self.auto.knowledge(cursor="not-a-valid-cursor")


if __name__ == "__main__":
    unittest.main()

