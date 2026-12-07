import hashlib
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from services.mesh import Mesh
from services.science_auto import ScienceAuto
from services.science_pack import create_pack
from services.science_transport import ScienceTransportClient, ScienceTransportError, ScienceTransportServer


class ScienceTransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.private = self.root / "private.pem"
        self.public = self.root / "public.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(self.private)], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(self.private), "-pubout", "-out", str(self.public)], check=True, capture_output=True)

    def _stage(self):
        pack = self.root / "source.sciencepack"
        knowledge = {"schemaVersion": 1, "entries": [{
            "id": "orca_education_1", "speciesId": "orca", "kind": "education",
            "summary": "A bounded cited fact.", "sources": ["https://www.fisheries.noaa.gov/"],
            "license": "Public-Domain", "approximation": True,
        }]}
        created = create_pack(pack, knowledge, "1.0.0", "2.0.0", self.private)
        mesh = Mesh(self.root)
        mesh.stage_content(pack, created["sha256"], "science", "1.0.0", owner="operator", expected_revision=0, request_id=str(uuid.uuid4()), public_key=self.public)
        return pack, created["sha256"]

    def test_manifest_chunk_download_and_resume_are_bounded(self):
        _pack, content_hash = self._stage()
        server = ScienceTransportServer(self.root, bind_host="127.0.0.1", advertise=False, allow_loopback=True)
        self.addCleanup(server.close)
        peer = server.peer()
        client = ScienceTransportClient(peer, allow_loopback=True)
        manifest = client.manifest()
        self.assertEqual(manifest["entries"][0]["hash"], content_hash)
        destination = self.root / "received.sciencepack"
        pending = destination.with_name(destination.name + ".pending")
        cached = self.root / "mesh-content" / content_hash
        pending.write_bytes(cached.read_bytes()[:32])
        result = client.download(content_hash, destination)
        self.assertEqual(result["hash"], content_hash)
        self.assertEqual(hashlib.sha256(destination.read_bytes()).hexdigest(), content_hash)
        self.assertFalse(pending.exists())

    def test_corrupt_resume_prefix_is_discarded_before_retry(self):
        _pack, content_hash = self._stage()
        server = ScienceTransportServer(self.root, bind_host="127.0.0.1", advertise=False, allow_loopback=True)
        self.addCleanup(server.close)
        client = ScienceTransportClient(server.peer(), allow_loopback=True)
        destination = self.root / "corrupt.sciencepack"
        pending = destination.with_name(destination.name + ".pending")
        pending.write_bytes(b"corrupt-prefix")
        with self.assertRaisesRegex(ScienceTransportError, "content digest"):
            client.download(content_hash, destination)
        self.assertFalse(pending.exists())

    def test_certificate_pin_and_content_allowlist_fail_closed(self):
        self._stage()
        server = ScienceTransportServer(self.root, bind_host="127.0.0.1", advertise=False, allow_loopback=True)
        self.addCleanup(server.close)
        peer = server.peer()
        peer["certificateDigest"] = "0" * 64
        with self.assertRaisesRegex(ScienceTransportError, "certificate mismatch"):
            ScienceTransportClient(peer, allow_loopback=True).manifest()
        with self.assertRaisesRegex(ScienceTransportError, "token"):
            ScienceTransportClient(dict(server.peer(), token="bad"), allow_loopback=True)

    def test_live_offline_mode_retires_transport(self):
        server = ScienceTransportServer(self.root, bind_host="127.0.0.1", advertise=False, allow_loopback=True)
        self.addCleanup(server.close)
        mesh = Mesh(self.root)
        mesh.command({
            "op": "mesh_configure",
            "requestId": str(uuid.uuid4()),
            "revision": mesh.read()["revision"],
            "mode": "offline",
            "publicShare": False,
            "cacheLimitBytes": 64 * 1024 * 1024,
        }, owner="operator")
        self.assertFalse(server.serving_enabled())
        with self.assertRaisesRegex(ScienceTransportError, "offline"):
            server.manifest([])

    def test_science_auto_sync_peer_runs_download_through_install_gates(self):
        source_root = self.root / "source-node"
        receiver_root = self.root / "receiver-node"
        source_root.mkdir()
        receiver_root.mkdir()
        pack = source_root / "published.sciencepack"
        knowledge = {"schemaVersion": 1, "entries": [{
            "id": "orca_education_1", "speciesId": "orca", "kind": "education",
            "summary": "A bounded cited fact.", "sources": ["https://www.fisheries.noaa.gov/"],
            "license": "Public-Domain", "approximation": True,
        }]}
        create_pack(pack, knowledge, "1.0.0", "2.0.0", self.private)
        content_hash = hashlib.sha256(pack.read_bytes()).hexdigest()
        Mesh(source_root).stage_content(pack, content_hash, "science", "1.0.0", owner="science-root", expected_revision=0, request_id=str(uuid.uuid4()), public_key=self.public)
        (receiver_root / "science-public.pem").write_bytes(self.public.read_bytes())
        server = ScienceTransportServer(source_root, bind_host="127.0.0.1", advertise=False, allow_loopback=True)
        self.addCleanup(server.close)
        receiver = ScienceAuto(receiver_root)
        real_client = ScienceTransportClient
        with patch("services.science_transport.ScienceTransportClient", side_effect=lambda peer: real_client(peer, allow_loopback=True)):
            result = receiver.sync_peer(server.peer(), owner="peer-owner")
        self.assertEqual(result["state"], "installed")
        self.assertEqual(result["staged"]["installed"]["state"], "active")
        self.assertIn(content_hash, Mesh(receiver_root).read()["content"])
        peers = Mesh(receiver_root).command({"op": "mesh_peers"})["peers"]
        self.assertEqual(len(peers), 1)
        self.assertFalse(peers[0]["verified"])
        self.assertIn(content_hash, peers[0]["contentHashes"])


if __name__ == "__main__":
    unittest.main()

