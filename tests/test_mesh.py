import hashlib
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from services.mesh import Mesh
from services.science_pack import create_pack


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
        self.assertEqual(status["transport"], "lan_content_tls")
        self.assertEqual(status["relay"], {"enabled": True, "maxHops": 3, "requiresPinnedTLS": True})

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

    def test_request_receipt_is_scoped_to_owner(self):
        request = str(uuid.uuid4())
        command = {
            "op": "mesh_configure", "requestId": request, "revision": 0,
            "mode": "lan", "publicShare": False, "cacheLimitBytes": 8 * 1024 * 1024,
        }
        self.mesh.command(command, owner="owner-a")
        with self.assertRaisesRegex(ValueError, "request conflict"):
            self.mesh.command(command, owner="owner-b")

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
            announce = fresh.command({"op": "mesh_announce"})
            content = fresh.command({"op": "mesh_content_list"})
            peers = fresh.command({"op": "mesh_peers"})
        self.assertEqual(status["state"], "disabled")
        self.assertEqual(announce["transport"], "none")
        self.assertEqual(content["state"], "disabled")
        self.assertEqual(peers["state"], "disabled")
        self.assertFalse((self.root / "fresh" / "mesh-v1.json").exists())

    def test_cache_symlink_is_rejected_before_any_content_write(self):
        root = self.root / "cache-symlink"
        mesh = Mesh(root)
        target = self.root / "outside-cache"
        target.mkdir()
        (root / "mesh-content").symlink_to(target, target_is_directory=True)
        source = self.root / "verified.bin"
        source.write_bytes(b"verified aquarium content")
        content_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "cache root"):
            mesh.stage_content(
                source,
                content_hash,
                "software",
                "1.0.0",
                owner="operator",
                expected_revision=0,
                request_id=str(uuid.uuid4()),
                verifier=lambda _: True,
            )
        self.assertEqual(list(target.iterdir()), [])

    def test_peer_observation_is_lease_bound_untrusted_and_reconcilable(self):
        peer_id = str(uuid.uuid4())
        content_hash = hashlib.sha256(b"peer-science").hexdigest()
        observed = self.command({
            "op": "mesh_peer_observe", "requestId": str(uuid.uuid4()),
            "revision": 0, "peerId": peer_id, "identityDigest": "a" * 64,
            "transport": "lan", "capabilities": ["mesh-v1", "science-content-v1"],
            "contentHashes": [content_hash], "leaseSeconds": 60,
        })
        self.assertEqual(observed["peerState"], "observed")
        self.assertFalse(observed["verified"])
        peers = self.mesh.command({"op": "mesh_peers"})["peers"]
        self.assertEqual(peers[0]["peerId"], peer_id)
        self.assertTrue(peers[0]["active"])
        reconcile = self.mesh.command({"op": "mesh_content_reconcile", "peerId": peer_id, "contentHashes": [content_hash]})
        self.assertEqual(reconcile["localMissing"], [content_hash])
        self.assertEqual(reconcile["relay"], {"eligible": True, "maxHops": 3, "requiresPinnedTLS": True, "contentHashes": [content_hash]})
        self.assertFalse(reconcile["transferAllowed"])
        revoked = self.command({
            "op": "mesh_peer_revoke", "requestId": str(uuid.uuid4()),
            "revision": 1, "peerId": peer_id,
        })
        self.assertTrue(revoked["removed"])
        self.assertEqual(self.mesh.command({"op": "mesh_peers"})["peers"], [])

    def test_science_content_stage_is_signature_checked_and_cached(self):
        private = self.root / "private.pem"
        public = self.root / "public.pem"
        import subprocess
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(private)], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)], check=True, capture_output=True)
        pack = self.root / "knowledge.sciencepack"
        knowledge = {"schemaVersion": 1, "entries": [{
            "id": "orca_education_1", "speciesId": "orca", "kind": "education",
            "summary": "A cited bounded educational projection.",
            "sources": ["https://www.fisheries.noaa.gov/"], "license": "Public-Domain",
            "approximation": True,
        }]}
        created = create_pack(pack, knowledge, "1.0.0", "2.0.0", private)
        staged = self.mesh.stage_content(pack, created["sha256"], "science", "1.0.0", owner="operator", expected_revision=0, request_id=str(uuid.uuid4()), public_key=public)
        self.assertTrue(staged["cached"])
        self.assertTrue((self.root / staged["cachePath"]).is_file())
        self.assertTrue(self.mesh.command({"op": "mesh_content_list"})["content"][0]["cached"])

    def test_stage_repairs_corrupted_cached_blob_before_advertising(self):
        source = self.root / "verified.bin"
        source.write_bytes(b"verified aquarium content")
        content_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        self.mesh.cache_root.mkdir(mode=0o700)
        cached = self.mesh.cache_root / content_hash
        cached.write_bytes(b"corrupted")
        self.mesh.stage_content(
            source,
            content_hash,
            "software",
            "1.0.0",
            owner="operator",
            expected_revision=0,
            request_id=str(uuid.uuid4()),
            verifier=lambda _: True,
        )
        self.assertEqual(cached.read_bytes(), source.read_bytes())

    def test_stage_evicts_old_signed_blob_before_failing_capacity(self):
        first = self.root / "first.bin"
        second = self.root / "second.bin"
        first.write_bytes(b"12345678")
        second.write_bytes(b"abcdefgh")
        first_hash = hashlib.sha256(first.read_bytes()).hexdigest()
        second_hash = hashlib.sha256(second.read_bytes()).hexdigest()
        self.command({
            "op": "mesh_configure", "requestId": str(uuid.uuid4()), "revision": 0,
            "mode": "lan", "publicShare": False, "cacheLimitBytes": 12,
        })
        self.mesh.stage_content(first, first_hash, "software", "1.0.0", owner="operator", expected_revision=1, request_id=str(uuid.uuid4()), verifier=lambda _: True)
        self.mesh.stage_content(second, second_hash, "software", "1.0.1", owner="operator", expected_revision=2, request_id=str(uuid.uuid4()), verifier=lambda _: True)
        entries = {row["hash"]: row for row in self.mesh.command({"op": "mesh_content_list"})["content"]}
        self.assertEqual(set(entries), {first_hash, second_hash})
        self.assertFalse(entries[first_hash]["cached"])
        self.assertTrue(entries[second_hash]["cached"])

    def test_cache_sweep_evicts_over_limit_but_retains_signed_directory(self):
        first = self.root / "first.bin"
        second = self.root / "second.bin"
        first.write_bytes(b"12345678")
        second.write_bytes(b"abcdefgh")
        first_hash = hashlib.sha256(first.read_bytes()).hexdigest()
        second_hash = hashlib.sha256(second.read_bytes()).hexdigest()
        self.command({
            "op": "mesh_configure", "requestId": str(uuid.uuid4()), "revision": 0,
            "mode": "lan", "publicShare": False, "cacheLimitBytes": 32,
        })
        self.mesh.stage_content(first, first_hash, "software", "1.0.0", owner="operator", expected_revision=1, request_id=str(uuid.uuid4()), verifier=lambda _: True)
        self.mesh.stage_content(second, second_hash, "software", "1.0.1", owner="operator", expected_revision=2, request_id=str(uuid.uuid4()), verifier=lambda _: True)
        self.command({
            "op": "mesh_configure", "requestId": str(uuid.uuid4()), "revision": 3,
            "mode": "lan", "publicShare": False, "cacheLimitBytes": 8,
        })
        command = {"op": "mesh_cache_sweep", "requestId": str(uuid.uuid4()), "revision": 4}
        first_result = self.command(command)
        replay = self.command(command)
        self.assertEqual(first_result, replay)
        self.assertEqual(first_result["evicted"], 1)
        entries = {row["hash"]: row for row in self.mesh.command({"op": "mesh_content_list"})["content"]}
        self.assertEqual(set(entries), {first_hash, second_hash})
        self.assertEqual(sum(bool(row["cached"]) for row in entries.values()), 1)

    def test_content_revoke_removes_metadata_and_cached_blob(self):
        source = self.root / "revoked.bin"
        source.write_bytes(b"content that must be revoked")
        content_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        self.mesh.stage_content(
            source,
            content_hash,
            "software",
            "1.0.0",
            owner="operator",
            expected_revision=0,
            request_id=str(uuid.uuid4()),
            verifier=lambda _: True,
        )
        command = {
            "op": "mesh_content_revoke",
            "requestId": str(uuid.uuid4()),
            "revision": 1,
            "contentHash": content_hash,
        }
        revoked = self.command(command)
        replay = self.command(command)
        self.assertTrue(revoked["removed"])
        self.assertTrue(revoked["cachedRemoved"])
        self.assertEqual(replay, revoked)
        self.assertEqual(self.mesh.command({"op": "mesh_content_list"})["content"], [])
        self.assertFalse((self.root / "mesh-content" / content_hash).exists())

    def test_revoke_without_cached_blob_reports_no_cache_removal(self):
        content_hash = hashlib.sha256(b"directory-only").hexdigest()
        self.command({
            "op": "mesh_content_advertise", "requestId": str(uuid.uuid4()), "revision": 0,
            "contentHash": content_hash, "packType": "software", "bytes": 13,
            "version": "1.0.0", "signed": True,
        })
        result = self.command({
            "op": "mesh_content_revoke", "requestId": str(uuid.uuid4()), "revision": 1,
            "contentHash": content_hash,
        })
        self.assertTrue(result["removed"])
        self.assertFalse(result["cachedRemoved"])

    def test_cache_sweep_removes_unadvertised_orphan(self):
        self.mesh.cache_root.mkdir(mode=0o700)
        orphan = self.mesh.cache_root / ("a" * 64)
        orphan.write_bytes(b"orphan")
        command = {
            "op": "mesh_cache_sweep",
            "requestId": str(uuid.uuid4()),
            "revision": 0,
        }
        result = self.command(command)
        replay = self.command(command)
        self.assertEqual(result["removed"], 1)
        self.assertEqual(replay, result)
        self.assertFalse(orphan.exists())

    def test_periodic_expiry_sweep_also_reclaims_orphan_cache(self):
        self.mesh.cache_root.mkdir(mode=0o700)
        orphan = self.mesh.cache_root / ("b" * 64)
        orphan.write_bytes(b"orphan")
        result = self.mesh.sweep_expired()
        self.assertEqual(result["cacheRemoved"], 1)
        self.assertFalse(orphan.exists())

    def test_hot_cache_access_is_newer_than_advertisement_timestamp(self):
        first = self.root / "first.bin"
        second = self.root / "second.bin"
        first.write_bytes(b"12345678")
        second.write_bytes(b"abcdefgh")
        first_hash = hashlib.sha256(first.read_bytes()).hexdigest()
        second_hash = hashlib.sha256(second.read_bytes()).hexdigest()
        self.command({
            "op": "mesh_configure", "requestId": str(uuid.uuid4()), "revision": 0,
            "mode": "lan", "publicShare": False, "cacheLimitBytes": 32,
        })
        self.mesh.clock=lambda: 100.0
        self.mesh.stage_content(first, first_hash, "software", "1.0.0", owner="operator", expected_revision=1, request_id=str(uuid.uuid4()), verifier=lambda _: True)
        self.mesh.stage_content(second, second_hash, "software", "1.0.1", owner="operator", expected_revision=2, request_id=str(uuid.uuid4()), verifier=lambda _: True)
        first_path = self.mesh.cache_root / first_hash
        second_path = self.mesh.cache_root / second_hash
        os_times = (100.0, 110.0)
        os.utime(first_path, (os_times[0], os_times[0]))
        os.utime(second_path, (os_times[1], os_times[1]))
        self.assertEqual(self.mesh._cache_eviction_candidates(self.mesh.read()), [first_hash, second_hash])
        self.assertTrue(self.mesh.touch_cached(first_hash))
        self.assertEqual(self.mesh._cache_eviction_candidates(self.mesh.read()), [second_hash, first_hash])

    def test_peer_sweep_removes_only_expired_observations(self):
        clock = [100.0]
        mesh = Mesh(self.root / "sweep", clock=lambda: clock[0])
        peer_id = str(uuid.uuid4())
        mesh.command({
            "op": "mesh_peer_observe", "requestId": str(uuid.uuid4()), "revision": 0,
            "peerId": peer_id, "identityDigest": "b" * 64, "transport": "lan",
            "capabilities": ["mesh-v1"], "contentHashes": [], "leaseSeconds": 5,
        }, owner="operator")
        clock[0] = 106.0
        result = mesh.command({"op": "mesh_peer_sweep", "requestId": str(uuid.uuid4()), "revision": 1}, owner="operator")
        self.assertEqual(result["removed"], 1)
        self.assertEqual(mesh.command({"op": "mesh_peers"})["peers"], [])

    def test_supervisor_sweep_is_idempotent_when_no_lease_has_expired(self):
        mesh = Mesh(self.root / "idle-sweep")
        first = mesh.sweep_expired()
        second = mesh.sweep_expired()
        self.assertEqual(first["removed"], 0)
        self.assertEqual(second["removed"], 0)
        self.assertEqual(first["revision"], second["revision"])

