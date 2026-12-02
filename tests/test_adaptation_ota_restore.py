"""Opt-in actual Godot midpoint wire -> SQLite -> frozen OTA candidate check."""
import copy
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from deployment import software_release as release
from services.world_store import WorldStore
from tools.adaptation_soak import inspect

@unittest.skipUnless(os.getenv("NEONOCEAN_ADAPTATION_FIXTURE"),"actual exported Godot fixture required")
class AdaptationOTAReplay(unittest.TestCase):
    def test_real_midgestation_backup_preflight(self):
        root=Path(__file__).resolve().parents[1]
        data=json.loads(Path(os.environ["NEONOCEAN_ADAPTATION_FIXTURE"]).read_text())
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
                release.cognition_trial_preflight(release_root,root,records,dict(os.environ))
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
