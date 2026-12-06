import subprocess
import tempfile
import unittest
from pathlib import Path

from services.science_pack import SciencePackError, SciencePackRegistry, create_pack, verify_pack


class SciencePackTests(unittest.TestCase):
    @staticmethod
    def knowledge(summary):
        return {"schemaVersion": 1, "entries": [{
            "id": "orca_hunt_1", "speciesId": "orca", "kind": "behavior",
            "summary": summary,
            "sources": ["https://www.fisheries.noaa.gov/"], "license": "Public-Domain",
            "approximation": True,
        }]}

    def test_signed_pack_round_trip_and_rollback_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            private = root / "private.pem"
            public = root / "public.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(private)], check=True, capture_output=True)
            subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)], check=True, capture_output=True)
            pack = root / "knowledge.sciencepack"
            knowledge = self.knowledge("Coordinated hunting is a bounded simulation approximation.")
            created = create_pack(pack, knowledge, "1.0.0", "2.0.0", private)
            self.assertEqual(created["entryCount"], 1)
            verified = verify_pack(pack, public)
            self.assertEqual(verified["packageType"], "science")
            self.assertEqual(verified["entryCount"], 1)
            with self.assertRaisesRegex(SciencePackError, "rollback"):
                verify_pack(pack, public, active_version="2.0.0")

    def test_registry_installs_atomically_and_rolls_back_explicitly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            private = root / "private.pem"
            public = root / "public.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(private)], check=True, capture_output=True)
            subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)], check=True, capture_output=True)
            first = root / "first.sciencepack"
            second = root / "second.sciencepack"
            create_pack(first, self.knowledge("First signed knowledge revision."), "1.0.0", "2.0.0", private)
            create_pack(second, self.knowledge("Second signed knowledge revision."), "1.1.0", "2.0.0", private)
            registry = SciencePackRegistry(root)
            installed = registry.install(first, public, owner="pi-operator", expected_revision=0)
            first_digest = installed["active"]["sha256"]
            self.assertEqual(installed["revision"], 1)
            knowledge = registry.knowledge(species_id="orca", kind="behavior")
            self.assertEqual(knowledge["total"], 1)
            self.assertEqual(knowledge["entries"][0]["license"], "Public-Domain")
            replay = registry.install(first, public, owner="pi-operator", expected_revision=1)
            self.assertTrue(replay["idempotent"])
            self.assertEqual(replay["revision"], 1)
            upgraded = registry.install(second, public, owner="pi-operator", expected_revision=1)
            second_digest = upgraded["active"]["sha256"]
            self.assertNotEqual(first_digest, second_digest)
            self.assertEqual(upgraded["revision"], 2)
            rolled_back = registry.rollback(first_digest, owner="pi-operator", expected_revision=2)
            self.assertEqual(rolled_back["active"]["sha256"], first_digest)
            self.assertEqual(rolled_back["revision"], 3)

    def test_registry_rejects_redirected_pack_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root / "outside-packs"
            outside.mkdir()
            (root / "science-packs").symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(SciencePackError, "pack root"):
                SciencePackRegistry(root).knowledge()

    def test_registry_rejects_audited_sequence_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            private = root / "private.pem"
            public = root / "public.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(private)], check=True, capture_output=True)
            subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)], check=True, capture_output=True)
            first = root / "first-audited.sciencepack"
            second = root / "second-audited.sciencepack"
            create_pack(first, self.knowledge("audited sequence one"), "1.0.0", "2.0.0", private, audit={"sequence": 1, "keyId": "science-root-v1"})
            create_pack(second, self.knowledge("audited sequence two"), "1.0.0", "2.0.0", private, audit={"sequence": 2, "keyId": "science-root-v1"})
            registry = SciencePackRegistry(root)
            registry.install(first, public, owner="pi-operator", expected_revision=0)
            upgraded = registry.install(second, public, owner="pi-operator", expected_revision=1)
            self.assertEqual(upgraded["active"]["sequence"], 2)
            with self.assertRaisesRegex(SciencePackError, "sequence rollback"):
                registry.install(first, public, owner="pi-operator", expected_revision=2)

