"""Resource V2 protocol and WorldStore atomic journal integration."""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from services import shared_identity as keys, shared_v2_store as v2
from services import shared_resource_v2 as resource, shared_resource_journal as journal
from services import shared_stock_plan as stock
from services.world_store import WorldStore
from services.shared_ledger_gate import require_inventory
from services.worlds import Worlds
from test_shared_transfer_lab import data, REPO


class SharedResourceV2Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.src=self.root/"source";self.dst=self.root/"target"
        self.ak,self.a,ap=keys.device(self.root/"a")
        self.bk,self.b,bp=keys.device(self.root/"b")
        self.pins={self.a:ap,self.b:bp}
        self.scopes={}
        for root,key,mass in ((self.src,self.ak,100),(self.dst,self.bk,20)):
            d=data(False);b=d["balance"]
            for k in stock.RESOURCE: b["resourceLedger"].setdefault(k,0)
            for k in stock.MATERIAL: b["materialLedger"].setdefault(k,0)
            b["stocks"]["krill"]=mass
            b["resourceLedger"]["stockOpening"]+=mass
            b["materialLedger"]["totalOpening"]+=mass
            b["sixPoolGate"]["opening"]+=mass
            b["sixPoolGate"]["current"]+=mass
            b.update(stockImported=0,importWindow=int(d["ecology"]["clock"]/3600),importUsed=0)
            store=WorldStore(root)
            try: store.save(d,now=1000)
            finally: store.close()
            self.scopes[root]=v2.enroll(root,key,confirmation=v2.CONFIRM)["scope"]
        self.activation=v2.target_activation(self.dst)
        self.id="a"*64

    def read(self,root):
        store=WorldStore(root,readonly=True)
        try: return store.load()
        finally: store.close()

    def offered(self):
        return resource.offer(self.read(self.dst),REPO,self.bk,self.pins,source=self.a,
            source_scope=self.scopes[self.src],target_scope=self.scopes[self.dst],activation=self.activation,
            id=self.id,kind="stock",rows=[{"id":"b"*64,"stock":"krill","amount":15}],
            source_index=0,now=1001)

    def apply(self,root,key,request,stamp):
        store=WorldStore(root)
        try:
            before=store.load()
            auth=v2.guard(root,store.db)
            after,event=journal.prepare(store,request,key,self.pins,REPO,auth,stamp,v2.target_activation(root))
            if after is not None:
                store.save(after,now=stamp,expected_head=before["snapshotId"],_v2_event=event)
            return event
        finally: store.close()

    def test_stock_debit_credit_settle_and_duplicate_retry(self):
        offered=self.offered()
        initial=[self.read(root) for root in (self.src,self.dst)]
        request={"kind":"resource_debit","offer":offered}
        debit=self.apply(self.src,self.ak,request,1001)
        self.assertEqual(self.apply(self.src,self.ak,request,1002),debit)
        self.assertEqual(self.read(self.src)["data"]["balance"]["stocks"]["krill"],85)
        self.assertEqual(self.read(self.dst),initial[1])
        request={"kind":"resource_credit","debit":debit["debit"]}
        credited=self.apply(self.dst,self.bk,request,1002)
        self.assertEqual(self.apply(self.dst,self.bk,request,1003),credited)
        self.assertEqual(self.read(self.dst)["data"]["balance"]["stocks"]["krill"],35)
        request={"kind":"resource_settle","debit":debit["debit"],"receipt":credited["receipt"]}
        settled=self.apply(self.src,self.ak,request,1003)
        self.assertEqual(self.apply(self.src,self.ak,request,1004),settled)
        after=[self.read(root) for root in (self.src,self.dst)]
        self.assertAlmostEqual(sum(s["data"]["balance"]["sixPoolGate"]["current"] for s in initial),
                               sum(s["data"]["balance"]["sixPoolGate"]["current"] for s in after))
        for root in (self.src,self.dst):
            store=WorldStore(root,readonly=True)
            try:
                require_inventory(store.load()["data"])
                self.assertTrue(v2.guard(root,store.db))
                self.assertEqual(v2.latest_roles(v2.events(store.db)),{})
            finally: store.close()

    def test_signature_tampering_and_admission_binding(self):
        offered=self.offered()
        proof=resource.admission(offered,self.bk,self.pins,self.activation,"c"*64,now=1001)
        resource.verify_admission(proof,offered,self.pins,"c"*64)
        with self.assertRaises(ValueError): resource.verify_admission(proof,offered,self.pins,"d"*64)
        bad=deepcopy(offered);bad["body"]["rows"][0]["amount"]=16
        with self.assertRaises(ValueError): resource.read_offer(bad,self.pins)
        after,debited=resource.debit(self.read(self.src),REPO,self.ak,self.pins,offered,self.scopes[self.src],now=1001)
        with self.assertRaises(ValueError):
            resource.credit(self.read(self.dst),REPO,self.bk,self.pins,debited,self.scopes[self.dst],
                activation={**self.activation,"worldId":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"},now=1002)

    def test_interrupted_checkpoint_replays_only_exact_resource_debit(self):
        offered=self.offered();before=self.read(self.src)
        request={"kind":"resource_debit","offer":offered}
        real=v2.advance
        def interrupted(*args):
            real(*args)
            raise OSError("injected after external checkpoint")
        with patch.object(v2,"advance",side_effect=interrupted):
            with self.assertRaises(OSError): self.apply(self.src,self.ak,request,1001)
        self.assertEqual(self.read(self.src),before)
        recovered=v2.recover_pending(self.src)
        self.assertGreater(recovered,before["snapshotId"])
        event=self.apply(self.src,self.ak,request,1002)
        self.assertEqual(event["kind"],"resource_debit")
        self.assertEqual(self.read(self.src)["data"]["balance"]["stocks"]["krill"],85)
        self.assertIsNone(v2.recover_pending(self.src))
