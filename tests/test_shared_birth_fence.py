import fcntl
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from services import shared_birth_fence as birth, shared_birth_reservation as detached
from services import shared_world_fence as fence, shared_offline_apply as offline, shared_identity as keys
from services.shared_eligibility import offspring_preview
from services.world_store import WorldStore
from services.worlds import Worlds
import test_shared_transfer_lab as lab


class SharedBirthFenceTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.mother, self.father = self.root/"mother", self.root/"father"
        self.mk,self.m,mp = keys.device(self.root/"m")
        self.fk,self.f,fp = keys.device(self.root/"f")
        self.pins = {self.m:mp,self.f:fp}
        # Reuse the already CI-verified breeding fixture.
        fixture = lab.SharedBreedingPreviewTests()
        fixture.setUp()
        self.snapshots = []
        for root,data in ((self.mother,fixture.dst),(self.father,fixture.src)):
            store = WorldStore(root)
            try:
                store.save(data,now=1000)
                self.snapshots.append(store.load())
            finally: store.close()
        self.args = dict(source_owner=self.m,target_owner=self.f,
                         source_epoch=fence.maintenance_epoch(Worlds(self.mother).context(),self.m),
                         target_epoch=fence.maintenance_epoch(Worlds(self.father).context(),self.f),
                         request_id="5"*64,now=1001)
        p = offspring_preview(*self.snapshots,fixture.OTHER,lab.UID,lab.REPO,**self.args)
        self.assertTrue(p["candidate"],p["reasons"])
        self.value = p["proposal"]

    def stage(self,root=None,key=None,confirm=offline.CONFIRM):
        return birth.stage(root or self.mother,*self.snapshots,self.value,key or self.mk,self.pins,
                           lab.REPO,confirm=confirm,now=1001)

    def test_real_head_sealed_and_replay(self):
        a = self.stage()
        b = self.stage(self.father,self.fk)
        birth.verify(self.value,self.m,a["proof"],self.pins)
        birth.verify(self.value,self.f,b["proof"],self.pins)
        self.assertEqual(a,self.stage())
        self.assertFalse(a["birthAllowed"])
        self.assertFalse(b["resumeAllowed"])
        for i,root in enumerate((self.mother,self.father)):
            with self.assertRaisesRegex(ValueError,"seal active"):
                fence.require_startable(root)
            store = WorldStore(root)
            try:
                self.assertEqual(store.load(),self.snapshots[i])
                with self.assertRaisesRegex(ValueError,"seal active"):
                    store.save(self.snapshots[i]["data"])
            finally: store.close()
        fake = keys.sign(self.mk,detached.transcript(self.value,self.m)).hex()
        with self.assertRaisesRegex(ValueError,"fenced proof"):
            birth.verify(self.value,self.m,fake,self.pins)

    def test_explicit_confirmation_and_running_engine_lock(self):
        with self.assertRaises(ValueError):
            self.stage(confirm="no")
        with (self.mother/"engine.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError): self.stage()
        self.assertFalse((self.mother/fence.SEAL).exists())

    def test_changed_head_rejected_before_seal(self):
        store = WorldStore(self.mother)
        try: store.save(self.snapshots[0]["data"],now=1001)
        finally: store.close()
        with self.assertRaisesRegex(ValueError,"fence head"): self.stage()
        self.assertFalse((self.mother/fence.SEAL).exists())

    def test_crash_after_seal_never_recreates_row(self):
        original = offline.seal_create
        def interrupt(root,marker):
            original(root,marker)
            raise RuntimeError("fault")
        with patch.object(offline,"seal_create",side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError,"fault"): self.stage()
        with self.assertRaisesRegex(ValueError,"fenced row missing"): self.stage()
        with self.assertRaisesRegex(ValueError,"seal active"): fence.require_startable(self.mother)

    def test_corrupt_proof_rejects_replay(self):
        self.stage()
        with sqlite3.connect(self.mother/"world.sqlite3") as db:
            db.execute("UPDATE "+birth.TABLE+" SET proof=?",("0"*128,))
        with self.assertRaisesRegex(ValueError,"fenced proof"): self.stage()
        with self.assertRaisesRegex(ValueError,"seal active"): fence.require_startable(self.mother)
