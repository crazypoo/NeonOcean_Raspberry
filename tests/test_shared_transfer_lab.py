import copy
import sqlite3
import tempfile
import unittest
from pathlib import Path
from services import shared_identity as keys, shared_transaction as tx
from services import shared_transfer_plan as planner
from services.shared_transfer_lab import Lab, audit_pair
from test_world_migration import fixture, UID

REPO=Path(__file__).resolve().parents[1]

def data(populated):
    d=fixture("atlantic","atlantic_shelf",populated)
    d["world"]["installed_specs"]={}
    d["foodWebRevision"]=1
    mass=12.5 if populated else 0
    if populated: d["world"]["creatures"][0]["structural_mass"]=mass
    d["balance"].update(boundaryMode="open",sixPoolGate={"mode":"parallel_calibration"},
                        bodyShadowMasses={UID:mass} if populated else {},
                        bodyShadowCurrent=mass,bodyShadow={"opening":mass,"immigration":0,"emigration":0})
    return d

def snapshot(value,sid):
    return {"data":value,"snapshotId":sid,"headSnapshotId":sid,"savedAt":1000,"recovered":False}

class SharedTransferLabTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.ak,self.a,ap=keys.device(self.root/"identity-a")
        self.bk,self.b,bp=keys.device(self.root/"identity-b")
        self.pins={self.a:ap,self.b:bp}
        self.src,self.dst=data(True),data(False)
        self.txid="a"*64
    def plan(self):
        return planner.plan(snapshot(self.src,1),snapshot(self.dst,2),UID,REPO,
                source_owner=self.a,target_owner=self.b,source_epoch="1"*64,
                target_epoch="2"*64,request_id=self.txid,now=1001)
    def open(self,side,initial=None):
        return Lab(self.root/("lab-a" if side==self.a else "lab-b"),
                   self.ak if side==self.a else self.bk,self.pins,initial)
    def proof(self,plan,phase):
        return keys.sign(self.ak,tx.transcript(plan["intent"],phase)).hex()
    def test_conservative_preflight_and_conservation(self):
        before=copy.deepcopy((self.src,self.dst))
        p=self.plan()
        self.assertTrue(p["candidate"],p.get("reasons"))
        self.assertEqual((self.src,self.dst),before)
        self.assertFalse(p["ecologyWrites"])
        self.assertEqual(p["manifest"]["moved"],{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(p["sourceAfter"]["world"]["creatures"],[])
        self.assertEqual(p["targetAfter"]["world"]["creatures"][0]["uuid"],UID)
        self.dst["life"]["mode"]="pet"
        self.assertIn("protected_mode",self.plan()["reasons"])
        self.dst["life"]["mode"]="natural"
        self.dst["ecology"]["temperature"]=40
        self.assertIn("water_conditions",self.plan()["reasons"])
    def test_partition_recovery_and_duplicate_credit(self):
        p=self.plan();prepare=self.proof(p,"prepare");commit=self.proof(p,"commit")
        a,b=self.open(self.a,self.src),self.open(self.b,self.dst)
        try:
            self.assertEqual(a.stage(p,prepare),"prepared")
            self.assertEqual(b.stage(p,prepare),"prepared")
            self.assertEqual(audit_pair(a,b,self.txid)["liveCopies"],1)
            with self.assertRaises(ValueError): b.credit(self.txid,prepare,commit)
            ack=b.prepared(self.txid)
            export=a.debit(self.txid,ack,commit)
            self.assertEqual(a.head()["world"]["creatures"],[])
            self.assertEqual(b.head()["world"]["creatures"],[])
            self.assertEqual(a.status(self.txid)["phase"],"debited")
            state=audit_pair(a,b,self.txid)
            self.assertEqual(state["liveCopies"],0)
            self.assertEqual(state["inTransit"],1)
            self.assertEqual(state["heldMass"],{"digest":2,"gut":3,"body":12.5})
            with self.assertRaises(ValueError): a.abort_source(self.txid)
        finally: a.close();b.close()
        a,b=self.open(self.a),self.open(self.b)
        try:
            self.assertEqual(a.debit(self.txid,ack,commit),export)
            imported=b.credit(self.txid,export,commit)
            self.assertEqual(b.credit(self.txid,export,commit),imported)
            self.assertEqual(audit_pair(a,b,self.txid)["inTransit"],0)
            self.assertEqual(a.settle(self.txid,imported),"settled")
            self.assertEqual(audit_pair(a,b,self.txid)["liveCopies"],1)
            self.assertEqual(len(b.head()["world"]["creatures"]),1)
            self.assertEqual(b.head()["world"]["creatures"][0]["uuid"],UID)
            self.assertEqual(planner.totals(b.head()),{"digest":2,"gut":3,"body":12.5})
            self.assertFalse(a.status(self.txid)["productionApplied"])
        finally: a.close();b.close()
    def test_abort_and_atomic_debit_fault(self):
        p=self.plan();prepare=self.proof(p,"prepare");commit=self.proof(p,"commit")
        a,b=self.open(self.a,self.src),self.open(self.b,self.dst)
        try:
            a.stage(p,prepare);b.stage(p,prepare)
            ack=b.prepared(self.txid)
            a.db.execute("CREATE TRIGGER fail_debit BEFORE UPDATE ON transfer WHEN NEW.phase='debited' BEGIN SELECT RAISE(ABORT,'injected'); END")
            with self.assertRaises(sqlite3.IntegrityError): a.debit(self.txid,ack,commit)
            self.assertEqual(a.head(),self.src)
            self.assertEqual(a.status(self.txid)["phase"],"prepared")
            self.assertEqual(a.db.execute("SELECT COUNT(*) FROM evidence WHERE phase='exported'").fetchone()[0],0)
            abort=a.abort_source(self.txid)
            self.assertEqual(b.abort_target(self.txid,abort),"aborted")
            with self.assertRaises(ValueError): a.debit(self.txid,ack,commit)
            self.assertEqual(b.head(),self.dst)
            self.assertEqual(audit_pair(a,b,self.txid)["liveCopies"],1)
        finally: a.close();b.close()
