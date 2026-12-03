import sqlite3
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from services import shared_v2_store as v2, shared_v2_capsule as cap, shared_identity as keys
from services import shared_world_fence as fence, shared_transfer_plan as plan
from services.world_store import WorldStore
from services.worlds import Worlds
from deployment.software_release import require_no_shared_reservation
from test_shared_transfer_lab import data, REPO, UID

class SharedV2StoreTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.src=self.root/"source";self.dst=self.root/"target"
        self.ak,self.a,ap=keys.device(self.root/"a");self.bk,self.b,bp=keys.device(self.root/"b")
        self.pins={self.a:ap,self.b:bp};self.confirm=v2.CONFIRM;self.id="9"*64
        for root,populated in ((self.src,True),(self.dst,False)):
            s=WorldStore(root)
            try: s.save(data(populated),now=1000)
            finally: s.close()
        self.before=[self.read(x) for x in (self.src,self.dst)]
        for root,key in ((self.src,self.ak),(self.dst,self.bk)): v2.enroll(root,key,confirmation=self.confirm)
    def read(self,root):
        s=WorldStore(root,readonly=True)
        try: return s.load()
        finally: s.close()
    def offer(self):
        return v2.offer(self.dst,self.bk,self.a,UID,self.id,REPO,confirmation=self.confirm,now=1001)
    def export(self,o):
        return v2.export(self.src,self.ak,self.pins,o,self.before[1],REPO,confirmation=self.confirm,now=1001)
    def arrival(self,c,now=1003):
        return v2.import_resident(self.dst,self.bk,self.pins,c,REPO,confirmation=self.confirm,now=now)
    def save(self,root,fn,now):
        s=WorldStore(root)
        try:
            old=s.load();fn(old["data"])
            return s.save(old["data"],now=now,expected_head=old["snapshotId"])
        finally: s.close()
    def test_target_advances_during_reservation_and_escrow_then_imports_latest(self):
        o=self.offer()
        self.save(self.dst,lambda d:d["world"].update(elapsed=150),1001)
        c=self.export(o)
        self.assertEqual(self.export(o),c)
        self.assertEqual(self.read(self.src)["data"]["world"]["creatures"],[])
        self.save(self.src,lambda d:d["world"].update(elapsed=160),1002)
        target_head=self.save(self.dst,lambda d:d["world"].update(elapsed=180),1002)
        before=self.read(self.dst)
        self.assertGreater(target_head,o["body"]["head"])
        receipt=self.arrival(c)
        arrived=self.read(self.dst)
        self.assertGreater(arrived["snapshotId"],target_head)
        self.assertEqual(arrived["data"]["world"]["elapsed"],180)
        self.assertEqual(plan.totals(arrived["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(arrived["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(self.arrival(c),receipt)
        self.assertEqual(self.read(self.dst),arrived)
        self.assertEqual(self.read(self.src)["data"]["world"]["elapsed"],160)
        for path in (self.src,self.dst):
            self.assertEqual(fence.require_startable(path,independent_release=True)["kind"],"resident_escrow_v2")
            with self.assertRaises(ValueError): require_no_shared_reservation(path/"world.sqlite3")
        s=WorldStore(self.src)
        try:
            with self.assertRaisesRegex(ValueError,"exported resident"):
                s.save(self.before[0]["data"],expected_head=s.load()["snapshotId"])
        finally: s.close()
    def test_unsuitable_target_stays_in_transit_and_forgery_is_rejected(self):
        o=self.offer();c=self.export(o)
        self.save(self.dst,lambda d:d["ecology"].update(temperature=40),1002)
        before=self.read(self.dst)
        with self.assertRaisesRegex(ValueError,"water or policy"): self.arrival(c)
        self.assertEqual(self.read(self.dst),before)
        bad=deepcopy(c);bad["body"]["creature"]["health"]=100
        with self.assertRaises(ValueError): self.arrival(bad)
        self.assertEqual(self.read(self.dst),before)
        self.save(self.dst,lambda d:d["ecology"].update(temperature=10),1003)
        self.arrival(c,1004)
    def test_fault_before_sql_commit_recovers_same_capsule_and_rejects_rollback(self):
        o=self.offer()
        store=WorldStore(self.src)
        old=self.root/"old.sqlite3"
        try: store.backup(old)
        finally: store.close()
        real=v2.advance
        def interrupted(*args):
            real(*args);raise OSError("interrupted after external publication")
        with patch.object(v2,"advance",side_effect=interrupted):
            with self.assertRaises(OSError): self.export(o)
        self.assertEqual(self.read(self.src),self.before[0])
        with self.assertRaisesRegex(ValueError,"latest external head mismatch"):
            fence.require_startable(self.src,independent_release=True)
        recovered=fence.with_stopped_active(self.src,lambda store,scope:v2.recover_pending(store.root))
        self.assertGreater(recovered,self.before[0]["snapshotId"])
        self.assertIsNone(fence.with_stopped_active(self.src,lambda store,scope:v2.recover_pending(store.root)))
        c=self.export(o)
        self.arrival(c)
        latest=self.save(self.src,lambda d:d["world"].update(elapsed=161),1004)
        with sqlite3.connect(old) as a,sqlite3.connect(self.src/"world.sqlite3") as b:a.backup(b)
        with self.assertRaises(ValueError): fence.require_startable(self.src,independent_release=True)
        with self.assertRaises(ValueError): fence.with_stopped_active(self.src,lambda store,scope:v2.recover_pending(store.root))
