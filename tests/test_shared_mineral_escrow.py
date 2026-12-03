import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from services import shared_mineral_escrow as escrow, shared_world_fence as fence
from services import shared_identity as keys, shared_offline_apply as offline
from services.world_store import WorldStore
from services.worlds import Worlds
from services.shared_ledger_gate import require_inventory
from deployment.software_release import require_no_shared_reservation
from test_shared_transfer_lab import data, REPO


class MineralEscrowTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.worlds=[root/"left",root/"right"]
        self.keys=[];self.owners=[];self.pins={}
        for i,world in enumerate(self.worlds):
            key,owner,pub=keys.device(root/("key"+str(i)))
            self.keys.append(key);self.owners.append(owner);self.pins[owner]=pub
            d=data(False);n=d["ecology"]["nutrients"]
            d["regionalEnvironment"]["waterColumn"]=[{"id":"surface","minDepth":0,"maxDepth":100,
                "nutrients":n,"horizontalWeights":[.125]*8}]
            store=WorldStore(world)
            try: store.save(d,now=1000)
            finally: store.close()
        self.before=[self.read(i) for i in range(2)]
        self.epochs=[fence.maintenance_epoch(Worlds(w).context(),o) for w,o in zip(self.worlds,self.owners)]
        self.request="a"*64

    def read(self,i):
        store=WorldStore(self.worlds[i],readonly=True)
        try: return store.load()
        finally: store.close()

    def stage(self,i,flow=32):
        return escrow.stage(self.worlds[i],*self.before,REPO,flow,1,self.keys[i],self.pins,
            owners=self.owners,epochs=self.epochs,request=self.request,confirm=offline.CONFIRM,now=1001)

    def apply(self,i,proof):
        return escrow.apply(self.worlds[i],self.request,self.keys[i],self.pins,proof,confirm=offline.CONFIRM)

    def test_real_sqlite_debit_credit_and_retry_after_interrupted_commit(self):
        source=self.stage(0);target=self.stage(1)
        self.assertEqual(source["body"],target["body"])
        self.assertEqual(target,self.stage(1))
        self.assertEqual([self.read(i) for i in range(2)],self.before)
        with self.assertRaises(ValueError): self.apply(1,target["prepared"])
        with patch.object(escrow.observe_growth,"append",side_effect=OSError("interrupted")):
            with self.assertRaises(OSError): self.apply(0,target["prepared"])
        self.assertEqual([self.read(i) for i in range(2)],self.before)
        debit=self.apply(0,target["prepared"])
        self.assertEqual(debit,self.apply(0,target["prepared"]))
        self.assertEqual(self.read(1),self.before[1])
        opening=sum(x["data"]["balance"]["sixPoolGate"]["current"] for x in self.before)
        self.assertAlmostEqual(opening-self.read(0)["data"]["balance"]["sixPoolGate"]["current"]-
                               self.read(1)["data"]["balance"]["sixPoolGate"]["current"],source["body"]["mass"])
        credit=self.apply(1,debit["receipt"])
        self.assertEqual(credit,self.apply(1,debit["receipt"]))
        after=[self.read(i) for i in range(2)]
        for snapshot in after: require_inventory(snapshot["data"])
        self.assertAlmostEqual(opening,sum(x["data"]["balance"]["sixPoolGate"]["current"] for x in after))
        for world in self.worlds:
            with self.assertRaises(ValueError): fence.require_startable(world,independent_release=True)
            with self.assertRaises(ValueError): require_no_shared_reservation(world/"world.sqlite3")

    def test_reverse_and_wrong_proposal_proof(self):
        a=self.stage(0,-32);b=self.stage(1,-32)
        self.assertEqual(a["body"],b["body"])
        wrong=escrow.sign(dict(a["body"],request="b"*64),"prepared",self.keys[0])
        with self.assertRaises(ValueError): self.apply(1,wrong)
        self.assertEqual([self.read(i) for i in range(2)],self.before)
        debit=self.apply(1,a["prepared"]);self.apply(0,debit["receipt"])
        self.assertGreater(self.read(0)["data"]["ecology"]["nutrients"],self.before[0]["data"]["ecology"]["nutrients"])
        self.assertLess(self.read(1)["data"]["ecology"]["nutrients"],self.before[1]["data"]["ecology"]["nutrients"])
