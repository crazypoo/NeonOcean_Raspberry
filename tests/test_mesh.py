import hashlib
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from services.mesh import Mesh


class MeshTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.mesh = Mesh(self.root)

    def command(self, value):
        return self.mesh.command(value, owner="ios-owner")

    def test_default_lan_projection_has_no_public_or_proxy_behavior(self):
        status = self.mesh.command({"op": "mesh_status"})
        self.assertEqual(status["state"], "lan_ready")
        self.assertFalse(status["publicShare"])
        self.assertFalse(status["hardwareDataUpload"])
        self.assertFalse(status["arbitraryProxy"])
        self.assertEqual(status["transport"], "lan_metadata_only")

    def test_configure_content_advertise_and_idempotent_replay(self):
        request = str(uuid.uuid4())
        configure = {
            "op": "mesh_configure", "requestId": request, "revision": 0,
            "mode": "mesh", "publicShare": True, "cacheLimitBytes": 8 * 1024 * 1024,
        }
        first = self.command(configure)
        self.assertEqual(first["mode"], "mesh")
        self.assertEqual(self.command(configure), first)
        content_hash = hashlib.sha256(b"science-pack").hexdigest()
        advertised = self.command({
            "op": "mesh_content_advertise", "requestId": str(uuid.uuid4()),
            "revision": 1, "contentHash": content_hash, "packType": "science",
            "bytes": 4096, "version": "1.0.0", "signed": True,
        })
        self.assertEqual(advertised["contentCount"], 1)
        content = self.mesh.command({"op": "mesh_content_list"})
        self.assertEqual(content["content"][0]["hash"], content_hash)

    def test_public_share_requires_mesh_and_zero_is_non_mutating(self):
        with self.assertRaisesRegex(ValueError, "public mode"):
            self.command({
                "op": "mesh_configure", "requestId": str(uuid.uuid4()), "revision": 0,
                "mode": "lan", "publicShare": True, "cacheLimitBytes": 4096,
            })
        self.mesh.command({"op": "mesh_status"})
        self.assertTrue(self.mesh.path.exists())
        before = self.mesh.path.read_bytes()
        with patch.dict("os.environ", {"NEONOCEAN_MESH": "0"}):
            with self.assertRaisesRegex(ValueError, "disabled"):
                self.command({
                    "op": "mesh_configure", "requestId": str(uuid.uuid4()), "revision": 0,
                    "mode": "offline", "publicShare": False, "cacheLimitBytes": 4096,
                })
        self.assertEqual(self.mesh.path.read_bytes(), before)

    def test_zero_on_fresh_root_does_not_provision_identity(self):
        fresh = Mesh(self.root / "fresh")
        with patch.dict("os.environ", {"NEONOCEAN_MESH": "0"}):
            status = fresh.command({"op": "mesh_status"})
        self.assertEqual(status["state"], "disabled")
        self.assertFalse((self.root / "fresh" / "mesh-v1.json").exists())

