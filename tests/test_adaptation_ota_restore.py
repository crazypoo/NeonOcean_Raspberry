"""Opt-in actual Godot midpoint wire -> SQLite -> frozen OTA candidate check."""
import copy
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from deployment import software_release as release
from services.world_store import WorldStore
from tools.adaptation_soak import inspect
from tools.build_software_bundle import build

@unittest.skipUnless(os.getenv("NEONOCEAN_ADAPTATION_FIXTURE"),"actual exported Godot fixture required")
class AdaptationOTAReplay(unittest.TestCase):
    def test_real_midgestation_backup_preflight(self):
        root=Path(__file__).resolve().parents[1]
        data=json.loads(Path(os.environ["NEONOCEAN_ADAPTATION_FIXTURE"]).read_text())
        # These are strict production integer fields, not tolerantly
        # coerced synthetic data. Verify the source serialization boundary.
        self.assertIs(type(data["world"]["population_revision"]),int)
        self.assertIs(type(data["world"]["regionRuntime"]["version"]),int)
        self.assertIs(type(data["world"]["regionRuntime"]["tick"]),int)
        self.assertEqual(len(data["life"]["broods"]),1)
        self.assertGreater(data["life"]["broods"][0]["remaining_biological"],0)
        with tempfile.TemporaryDirectory(prefix="neon-adaptation-ota-") as home:
            base=Path(home)
            world=base/"world"
            world.mkdir()
            store=WorldStore(world)
            try:
                head=store.save(data)
                saved=store.load()
                self.assertEqual(saved["headSnapshotId"],head)
                self.assertTrue(inspect(None,saved)["sixPoolPassed"])
                self.assertEqual(saved["data"]["life"]["broods"],data["life"]["broods"])
                release_root=base/"release"
                release_root.mkdir()
                records=release.backup_world_set(release_root,{"legacy":world})
                env={**os.environ,"NEONOCEAN_COGNITION_RESTORE_DIAGNOSTICS":"1"}
                release.cognition_trial_preflight(release_root,root,records,env)
                self.assertEqual(store.load()["headSnapshotId"],head)
                self.assertFalse((release_root/"trial.json").exists())
                bad=copy.deepcopy(data)
                brood=bad["life"]["broods"][0]
                brood["genome_a"]["speed"]=1.3 if brood["genome_a"]["speed"]!=1.3 else .7
                brood["genome_aF64"]["speed"]=struct.pack("<d",brood["genome_a"]["speed"]).hex()
                with self.assertRaisesRegex(ValueError,"hereditary wire schema"):
                    release.hereditary_wire_preflight(root,bad)
                with self.assertRaisesRegex(ValueError,"renderer restore failed"):
                    release.cognition_renderer_preflight(root,json.dumps(bad,allow_nan=False).encode(),dict(os.environ))
                self.assertEqual(store.load()["headSnapshotId"],head)
            finally:
                store.close()
            # Exercise the real signed release manager, not a mocked
            # renderer or an installed release. A temporary key and all
            # policy/database paths are confined to this test directory.
            key,pub=base/"test-key.pem",base/"test-public.pem"
            subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(key)],check=True,capture_output=True)
            subprocess.run(["openssl","pkey","-in",str(key),"-pubout","-out",str(pub)],check=True,capture_output=True)
            old=base/"old"
            old.mkdir()
            release.point(release_root/"current",old)
            build(root,"HEAD",release_root/"candidate.zip",key,1,"1.0.0")
            release.state(release_root,phase=release.QUEUED,candidate=1)
            env.update(XDG_DATA_HOME=str(base/"data"),NEONOCEAN_SCENE_ROOT=str(base/"scenes"),NEONOCEAN_ECOLOGY_ROOT=str(base/"ecology"))
            journal=release.activate(release_root,world,pub,env)
            self.assertEqual((release_root/"current").resolve(),Path(journal["new"]))
            self.assertTrue((release_root/"trial.json").is_file())
            # Roll back the actual signed trial and confirm exact source
            # state; no long-lived supervisor or real-device update.
            release.rollback_locked(release_root,world,{"legacy":world},env)
            self.assertEqual((release_root/"current").resolve(),old)
            self.assertFalse((release_root/"trial.json").exists())
            restored=WorldStore(world)
            try:
                result=restored.load()
                self.assertEqual(result["headSnapshotId"],head)
                self.assertEqual(result["data"],saved["data"])
                self.assertTrue(inspect(None,result)["sixPoolPassed"])
            finally:
                restored.close()
