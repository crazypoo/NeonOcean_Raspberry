"""Process-crash durability using the actual WorldStore; not physical power loss."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from services.world_store import WorldStore

UID = "12345678-1234-4234-8234-123456789abc"
DEAD = "12345678-1234-4234-8234-123456789abd"
CHILD = r"""
import json, os, signal, sys
from services.world_store import WorldStore
store = WorldStore(sys.argv[1])
def before_commit(sql):
    if sql.strip().upper() == "COMMIT":
        os.kill(os.getpid(), signal.SIGKILL)
if sys.argv[2] == "before":
    store.db.set_trace_callback(before_commit)
store.save(json.loads(sys.argv[3]))
# Deliberately do not close or checkpoint the WAL.
os.kill(os.getpid(), signal.SIGKILL)
"""

def fixture(age, health, archived=False):
    data = {"schemaVersion": 1,
            "world": {"creatures": [{"uuid": UID, "spec": {"id": "neon_fish"},
                                     "sex": "male", "age_seconds": age, "stage": "adult",
                                     "health": health, "generation": 0, "protected": False}],
                      "foods": []},
            "life": {"lineage": {UID: {"uuid": UID, "children": [], "parents": []}},
                     "events": [], "pairs": [], "broods": [], "births": 0, "deaths": 0,
                     "mutations": 0, "mode": "pet", "time_scale": 1,
                     "nativeAgeLayout": {UID: 7}},
            "ecology": {"detritus": [], "oxygen": 90, "quality": 95, "nutrients": 12},
            "territory": {"sites": []}, "social": {"relations": {}},
            "scene": {"active": "mixed_ocean"}, "archiveCandidates": []}
    if archived:
        data["life"]["lineage"][DEAD] = {"uuid": DEAD, "children": [], "parents": [], "death_at": 10}
        data["archiveCandidates"] = [DEAD]
        data["life"]["deaths"] = 1
    return data

@unittest.skipUnless(os.name == "posix", "requires POSIX SIGKILL")
class WorldCrashTests(unittest.TestCase):
    def test_commit_boundary(self):
        with tempfile.TemporaryDirectory() as root:
            initial = WorldStore(root)
            old_id = initial.save(fixture(30, 90))
            initial.close()
            new = fixture(60, 70, True)
            for phase in ("before", "after"):
                child = subprocess.run([sys.executable, "-c", CHILD, root, phase, json.dumps(new)],
                                       cwd=Path(__file__).resolve().parents[1],
                                       capture_output=True, text=True, timeout=30)
                self.assertEqual(child.returncode, -signal.SIGKILL, child.stderr)
                restored = WorldStore(root)
                try:
                    self.assertEqual(restored.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    result = restored.load()
                    data = result["data"]
                    self.assertEqual(data["life"]["nativeAgeLayout"], {UID: 7})
                    self.assertEqual(data["world"]["creatures"][0]["uuid"], UID)
                    if phase == "before":
                        self.assertEqual(result["snapshotId"], old_id)
                        self.assertEqual(data["world"]["creatures"][0]["age_seconds"], 30)
                        self.assertEqual(data["world"]["creatures"][0]["health"], 90)
                        self.assertEqual(data["life"]["deaths"], 0)
                        self.assertIsNone(restored.archived_lineage(DEAD, data, result["snapshotId"]))
                    else:
                        self.assertGreater(result["snapshotId"], old_id)
                        self.assertEqual(data["world"]["creatures"][0]["age_seconds"], 60)
                        self.assertEqual(data["world"]["creatures"][0]["health"], 70)
                        self.assertEqual(data["life"]["deaths"], 1)
                        self.assertEqual(restored.archived_lineage(DEAD, data, result["snapshotId"])["death_at"], 10)
                finally:
                    restored.close()
