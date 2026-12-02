"""Real process-death recovery checks on fresh temporary SQLite worlds.

This is not a physical power cut or a flash durability certification.
Never accepts a live world directory or terminates the aquarium process.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import sys
import tempfile
import unittest

from services.world_store import WorldStore, RETAIN
from services import snapshot_delta
from test_world_store import sample, UID

# A fresh child calls the actual fenced WorldStore.save. The trace hook
# blocks immediately before SQLite executes COMMIT, after all writes
# have been issued; the post-commit hook blocks after save returns.
CHILD = r"""
import json, signal, sys
from services.world_store import WorldStore
root, phase, head = sys.argv[1:]
store = WorldStore(root)
data = json.load(sys.stdin)
def wait_at_boundary(marker):
    print(marker, flush=True)
    while True:
        signal.pause()
def trace(sql):
    if sql.strip().upper() == "COMMIT":
        wait_at_boundary("BEFORE_COMMIT")
if phase == "before":
    store.db.set_trace_callback(trace)
sid = store.save(data, expected_head=int(head))
if phase == "after":
    wait_at_boundary("AFTER_COMMIT:" + str(sid))
raise RuntimeError("unexpected return from crash boundary")
"""


def fixture(index):
    data = sample(90-index)
    data["world"]["creatures"][0]["spec"]["id"] = "orca"
    data["world"]["creatures"][0]["orca_population_model"] = "north_pacific_resident"
    f64 = lambda x: struct.pack("<d", x).hex()
    kind = "orca_mammal_intercept"
    data["cognition"] = {"version": 2, "clock": f64(0.0), "rows": {
        UID: {kind+":4": {"kind": kind, "region": 4, "at": f64(0.0),
                         "tick": "0", "count": index+1,
                         "strength": f64(0.12345678901234567+index*.05)}}}}
    return data


@unittest.skipUnless(os.name == "posix", "requires POSIX process kill")
class CognitionCrashRecovery(unittest.TestCase):
    def kill_writer(self, root, phase, head, data):
        # Keep production environment overrides out of the child.
        env = {k:v for k,v in os.environ.items() if not k.startswith("NEONOCEAN_")}
        env["NEONOCEAN_BACKGROUND_DELTA_AUDIT"] = "1"
        repo = Path(__file__).resolve().parents[1]
        with subprocess.Popen(
            [sys.executable, "-c", CHILD, str(root), phase, str(head)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, cwd=repo, env=env
        ) as child:
            try:
                child.stdin.write(json.dumps(data, allow_nan=False))
                child.stdin.close()
                readable, _, _ = select.select([child.stdout], [], [], 20)
                self.assertTrue(readable, "writer did not reach crash boundary")
                line = child.stdout.readline().strip()
                if not line:
                    self.fail("writer exited before boundary: "+child.stderr.read())
                if phase == "before":
                    self.assertEqual(line, "BEFORE_COMMIT")
                else:
                    self.assertEqual(line, "AFTER_COMMIT:"+str(head+1))
                # An independent read-only connection must see exactly the
                # last committed head while the child is blocked.
                observer = WorldStore(root, readonly=True)
                try:
                    observed = observer.load()
                    visible_head = head if phase == "before" else head+1
                    self.assertEqual(observed["snapshotId"], visible_head)
                    self.assertEqual(observed["headSnapshotId"], visible_head)
                    self.assertEqual(observed["data"], fixture(RETAIN-1) if phase == "before" else data)
                finally:
                    observer.close()
                child.kill()  # SIGKILL: no cleanup, close or rollback in child
                self.assertEqual(child.wait(timeout=10), -signal.SIGKILL)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=10)

    def assert_exact_head(self, root, head, expected):
        store = WorldStore(root)
        try:
            self.assertEqual(store.db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            loaded = store.load()
            self.assertEqual(loaded["snapshotId"], head)
            self.assertEqual(loaded["headSnapshotId"], head)
            self.assertFalse(loaded["recovered"])
            self.assertEqual(loaded["data"], expected)
            raw, digest = store.db.execute("SELECT payload,digest FROM snapshots WHERE id=?", (head,)).fetchone()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)
            self.assertEqual(snapshot_delta.verify(store.db, head), raw)
            self.assertEqual(store.db.execute("SELECT value FROM metadata WHERE key='last_snapshot'").fetchone()[0], str(head))
            retained = [row[0] for row in store.db.execute("SELECT id FROM snapshots ORDER BY id")]
            self.assertEqual(retained, list(range(head-RETAIN+1, head+1)))
            self.assertEqual(store.db.execute("SELECT COUNT(*) FROM snapshot_deltas WHERE target_id NOT IN (SELECT id FROM snapshots) OR base_id NOT IN (SELECT id FROM snapshots)").fetchone()[0], 0)
        finally:
            store.close()

    def test_kill_before_and_after_commit(self):
        from unittest.mock import patch
        for phase in ("before", "after"):
            # A caller may select a test filesystem; always make a fresh
            # child directory and never use an existing world as the target.
            parent = os.getenv("NEONOCEAN_COGNITION_CRASH_TEST_PARENT") or None
            with self.subTest(phase=phase), tempfile.TemporaryDirectory(prefix="neon-cognition-crash-", dir=parent) as tmp:
                root = Path(tmp)
                # Fill the retention ring first: interrupted prune, delta
                # append and last_snapshot metadata must be atomic as well.
                with patch.dict(os.environ, {"NEONOCEAN_BACKGROUND_DELTA_AUDIT": "1"}):
                    store = WorldStore(root)
                    try:
                        head = store.save(fixture(0))
                        for index in range(1, RETAIN):
                            head = store.save(fixture(index), expected_head=head)
                    finally:
                        store.close()
                old = fixture(RETAIN-1)
                new = fixture(RETAIN)
                self.kill_writer(root, phase, head, new)
                expected_head = head if phase == "before" else head+1
                self.assert_exact_head(root, expected_head, old if phase == "before" else new)
                # Reopen and continue writing from the exact recovered head.
                with patch.dict(os.environ, {"NEONOCEAN_BACKGROUND_DELTA_AUDIT": "1"}):
                    store = WorldStore(root)
                    try:
                        resumed = store.save(fixture(RETAIN+1), expected_head=expected_head)
                        self.assertGreater(resumed, expected_head)
                        with self.assertRaisesRegex(ValueError, "fenced snapshot head"):
                            store.save(copy.deepcopy(new), expected_head=head)
                    finally:
                        store.close()
                self.assert_exact_head(root, resumed, fixture(RETAIN+1))
