import fcntl
import hashlib
import tempfile
import unittest
from pathlib import Path
from services import shared_world_fence as fence, shared_transaction as tx, shared_identity as keys
from services.world_store import WorldStore
from services.worlds import Worlds
from test_world_store import sample, UID

class SharedWorldFenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.master=self.root/"world"
        self.store=WorldStore(self.master)
        self.addCleanup(self.store.close)
        self.head=self.store.save(sample())
        self.ak,self.a,ap=keys.device(self.root/"a")
        _,self.b,bp=keys.device(self.root/"b")
        self.pins={self.a:ap,self.b:bp}
        self.epoch=fence.maintenance_epoch(Worlds(self.master).context(),self.a)
        digest=self.store.db.execute("SELECT digest FROM snapshots WHERE id=?",(self.head,)).fetchone()[0]
        self.manifest={"sourceBefore":digest}
        self.body={"version":1,"kind":"migration_intent","id":"1"*64,
                   "source":self.a,"target":self.b,"sourceEpoch":self.epoch,"targetEpoch":"3"*64,
                   "sourceRevision":self.head,"targetRevision":1,"subject":UID,
                   "species":"neon_fish","payloadDigest":hashlib.sha256(tx.canonical(self.manifest)).hexdigest()}
        self.proof=keys.sign(self.ak,tx.transcript(self.body,"prepare")).hex()
    def reserve(self):
        return fence.reserve_active(self.master,self.body,self.manifest,self.proof,self.pins,self.a)
    def test_persistent_guard_and_explicit_cancel(self):
        before=self.store.load()
        marker=self.reserve()
        self.assertEqual(self.reserve(),marker)
        self.assertEqual(self.store.load(),before)
        reopened=WorldStore(self.master)
        try:
            self.assertEqual(fence.read(reopened.db),marker)
            for action in (lambda: reopened.save(sample()),reopened.reset,
                           lambda: reopened.repair_head_payload(self.head),
                           lambda: fence.require_startable(self.master),
                           lambda: Worlds(self.master).durable_head("legacy")):
                with self.assertRaisesRegex(ValueError,"reservation active"): action()
            self.assertEqual(reopened.load(),before)
        finally: reopened.close()
        with self.assertRaises(ValueError): fence.cancel_active(self.master,"2"*64)
        self.assertTrue(fence.cancel_active(self.master,self.body["id"]))
        self.assertFalse(fence.cancel_active(self.master,self.body["id"]))
        self.assertIsNone(fence.read(self.store.db))
        self.assertGreater(self.store.save(sample()),self.head)
        with self.assertRaisesRegex(ValueError,"head changed"): self.reserve()
    def test_backup_restore_rejects_reservation(self):
        self.reserve()
        backup=self.root/"reserved.sqlite3"
        self.store.backup(backup)
        other=WorldStore(self.root/"other")
        try:
            old=other.save(sample())
            with self.assertRaisesRegex(ValueError,"reservation active"): other.restore(backup)
            self.assertEqual(other.load()["snapshotId"],old)
            with self.assertRaisesRegex(ValueError,"reservation active"): self.store.restore(backup)
        finally: other.close()
    def test_software_trial_and_rollback_do_not_replace_reserved_world(self):
        from deployment import software_release as release
        release_root=self.root/"release"
        release_root.mkdir()
        roots={"legacy":self.master}
        records=release.backup_world_set(release_root,roots)
        self.reserve()
        before=self.store.load()
        with self.assertRaisesRegex(ValueError,"reservation active"):
            release.backup_world_set(release_root,roots)
        with self.assertRaisesRegex(ValueError,"reservation active"):
            release.restore_world_set(release_root,roots,records)
        with self.assertRaisesRegex(ValueError,"reservation active"):
            release.restore_world(self.master,release_root/"trial-worlds"/"legacy.sqlite3",True)
        self.assertEqual(self.store.load(),before)
        self.assertIsNotNone(fence.read(self.store.db))
        self.assertTrue(fence.cancel_active(self.master,self.body["id"]))
        self.assertIsNone(fence.read(self.store.db))

    def test_supervisor_and_engine_lock_admission(self):
        for name in ("supervisor.lock","engine.lock"):
            with (self.master/name).open("a") as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with self.assertRaises(BlockingIOError): self.reserve()
            self.assertIsNone(fence.read(self.store.db))
    def test_changed_head_or_payload_retains_fence(self):
        self.reserve()
        with self.store.db:
            self.store.db.execute("UPDATE snapshots SET digest=? WHERE id=?",("0"*64,self.head))
        with self.assertRaises(ValueError): fence.cancel_active(self.master,self.body["id"])
        self.assertIsNotNone(fence.read(self.store.db))
