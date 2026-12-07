import tempfile
import unittest
import uuid
from pathlib import Path

from services.intelligence import query as intelligence_query
from services.device import Device
from services.mesh import Mesh
from services.notify import Notify
from services.product import query as product_query
from services.push_v1 import make_event
from services.world_store import WorldStore
from services.worlds import Worlds
from test_world_store import UID, sample


class PiPlanVerticalSliceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.worlds = Worlds(self.root)
        store = WorldStore(self.root)
        try:
            store.save(sample())
        finally:
            store.close()

    def test_intelligence_profile_status_and_committed_explanation(self):
        profile = intelligence_query({"op": "intelligence_profile", "speciesId": "orca"}, self.worlds)
        self.assertIn("echolocation", profile["senses"])
        self.assertTrue(profile["socialModel"]["cooperativeHunt"])
        status = intelligence_query({"op": "intelligence_status"}, self.worlds)
        self.assertEqual(status["residentCount"], 1)
        explanation = intelligence_query({"op": "intelligence_explain", "uuid": UID}, self.worlds)
        self.assertEqual(explanation["uuid"], UID)
        self.assertFalse(explanation["causalClaim"])
        self.assertFalse(explanation["ecologyWrites"])

    def test_product_status_passport_and_backup_manifest_are_read_only(self):
        before = self.worlds.snapshot("legacy")["snapshotId"]
        status = product_query({"op": "product_status"}, self.worlds)
        self.assertFalse(status["privacy"]["hardwareUpload"])
        passport = product_query({"op": "product_life_passport", "uuid": UID}, self.worlds)
        self.assertEqual(passport["speciesId"], "neon_fish")
        backup = product_query({"op": "product_backup_manifest"}, self.worlds)
        self.assertIn(backup["state"], ("valid", "blocked"))
        self.assertEqual(self.worlds.snapshot("legacy")["snapshotId"], before)

    def test_device_protocol_exposes_pi_vertical_capabilities(self):
        device = Device(self.root)
        device.worlds = self.worlds
        capabilities = device.query({"op": "info"})["capabilities"]
        for capability in ("science_knowledge_v1", "mesh_peer_v1", "mesh_reconcile_v1", "mesh_content_revoke_v1", "mesh_cache_sweep_v1", "notify_v1"):
            self.assertIn(capability, capabilities)
        self.assertEqual(device.query({"op": "science_knowledge"})["entries"], [])

    def test_notify_register_claim_ack_and_payload_redacts_endpoint(self):
        notify = Notify(self.root)
        device_id = str(uuid.uuid4())
        register = notify.command({
            "op": "notify_subscription_register", "requestId": str(uuid.uuid4()),
            "deviceId": device_id, "worldId": "legacy", "worldEpoch": 0,
            "platform": "ios", "environment": "sandbox", "endpoint": "abcdef0123456789",
            "locale": "en", "eventKinds": ["creature.life.birth"], "expectedRevision": None,
        }, owner="owner", worlds=self.worlds)
        self.assertNotIn("endpoint", register)
        status = notify.status()
        self.assertEqual(status["subscriptions"], 1)
        claim = notify.command({"op": "notify_claim", "requestId": str(uuid.uuid4()), "limit": 1}, owner="worker", worlds=self.worlds)
        self.assertEqual(claim["claims"], [])
        event = make_event(event_id="legacy:" + "a" * 64, world_id="legacy", world_epoch=0, kind="creature.life.birth", snapshot_id=1, sequence=1, life_time=1, now=2)
        payload = notify.command({"op": "notify_payload_preview", "event": event, "locale": "en"}, worlds=self.worlds)
        self.assertFalse(payload["payload"]["neonocean"]["ecologyWrites"])

    def test_notify_supervisor_sync_is_active_world_fenced_and_provider_neutral(self):
        notify = Notify(self.root)
        result = notify.sync_active(self.worlds, now=100.0)
        self.assertEqual(result["state"], "synced")
        self.assertEqual(result["worldId"], "legacy")
        self.assertEqual(result["worldEpoch"], 0)
        self.assertFalse(result["ecologyWrites"])
        self.assertFalse(notify.status()["providerCredentialsOnNode"])

    def test_notify_database_symlink_is_rejected(self):
        target = self.root / "outside.sqlite3"
        target.write_bytes(b"not a notification database")
        (self.root / "push.sqlite3").symlink_to(target)
        with self.assertRaisesRegex(ValueError, "notify database"):
            Notify(self.root).status()

