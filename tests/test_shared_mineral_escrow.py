import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from copy import deepcopy
from deployment.software_release import shared_external_fence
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


    def inspect(self,i):
        return escrow.inspect(self.worlds[i],self.request,self.keys[i],self.pins,confirm=offline.CONFIRM)

    def settle(self,i,proof):
        return escrow.settle(self.worlds[i],self.request,self.keys[i],self.pins,proof,confirm=offline.CONFIRM)

    def recover(self,i):
        return escrow.recover(self.worlds[i],self.request,self.keys[i],self.pins,confirm=offline.CONFIRM)

    def test_durable_recovery_and_bilateral_settlement(self):
        self.stage(0);target=self.stage(1)
        self.assertIsNone(self.recover(0)["pendingDecision"])
        with self.assertRaises(ValueError): self.settle(0,target["prepared"])
        with patch.object(escrow.observe_growth,"append",side_effect=OSError("interrupted")):
            with self.assertRaises(OSError): self.apply(0,target["prepared"])
        state=self.inspect(0)
        self.assertEqual(state["phase"],"staged")
        self.assertEqual(state["pendingDecision"]["peer"],target["prepared"])
        debit=self.recover(0)
        self.assertEqual(debit["phase"],"debited")
        self.assertIsNone(debit["pendingDecision"])
        self.assertEqual(self.recover(0),debit)
        with patch.object(escrow.observe_growth,"append",side_effect=OSError("interrupted")):
            with self.assertRaises(OSError): self.apply(1,debit["receipt"])
        self.assertEqual(self.inspect(1)["pendingDecision"]["peer"],debit["receipt"])
        credit=self.recover(1)
        self.assertEqual(credit["phase"],"credited")
        self.assertFalse(credit["settled"])
        before=[self.read(i) for i in range(2)]
        with self.assertRaises(ValueError): self.settle(0,debit["receipt"])
        settled=self.settle(0,credit["receipt"])
        self.assertTrue(settled["settled"])
        self.assertFalse(self.inspect(1)["settled"])
        ack=settled["settlement"]
        bad=deepcopy(ack);bad["body"]["request"]="b"*64
        with self.assertRaises(ValueError): self.settle(1,bad)
        self.assertFalse(self.inspect(1)["settled"])
        done=self.settle(1,ack)
        self.assertTrue(done["settled"])
        self.assertEqual(settled,self.settle(0,credit["receipt"]))
        self.assertEqual(done,self.settle(1,ack))
        self.assertEqual(before,[self.read(i) for i in range(2)])
        for i in range(2):
            self.assertFalse(self.inspect(i)["resumeAllowed"])
            with self.assertRaises(ValueError):
                fence.require_startable(self.worlds[i],independent_release=True)

    def test_corrupt_external_decision_blocks_recovery_and_settlement(self):
        self.stage(0);target=self.stage(1)
        with patch.object(escrow.observe_growth,"append",side_effect=OSError("interrupted")):
            with self.assertRaises(OSError): self.apply(0,target["prepared"])
        path=shared_external_fence(self.worlds[0]).parent/"mineral-decision.json"
        path.write_bytes(b"{}")
        before=[self.read(i) for i in range(2)]
        with self.assertRaises(ValueError): self.recover(0)
        with self.assertRaises(ValueError): self.settle(0,target["prepared"])
        self.assertEqual(before,[self.read(i) for i in range(2)])


    def test_local_stock_candidates_recheck_current_receiver_without_source_snapshot(self):
        from services import shared_stock_plan as stock
        def world(mass,used=0):
            d=data(False);b=d["balance"]
            for k in stock.RESOURCE: b["resourceLedger"].setdefault(k,0)
            for k in stock.MATERIAL: b["materialLedger"].setdefault(k,0)
            b["stocks"]["krill"]=mass
            b["resourceLedger"]["stockOpening"]+=mass
            b["materialLedger"]["totalOpening"]+=mass
            b["sixPoolGate"]["opening"]+=mass
            b["sixPoolGate"]["current"]+=mass
            b.update(stockImported=0,importWindow=int(d["ecology"]["clock"]/3600),importUsed=used)
            return d
        src,dst=world(100),world(20)
        rows=[{"id":"b"*64,"stock":"krill","amount":15},
              {"id":"a"*64,"stock":"krill","amount":25}]
        original=deepcopy((src,dst))
        debit=stock.local_candidate(src,rows,direction="debit")
        credit=stock.local_candidate(dst,rows,direction="credit")
        self.assertEqual(debit,stock.local_candidate(src,list(reversed(rows)),direction="debit"))
        self.assertEqual(debit["mass"],40)
        self.assertEqual(credit["data"]["balance"]["stocks"]["krill"],60)
        self.assertEqual(debit["data"]["balance"]["stocks"]["krill"],60)
        self.assertAlmostEqual(sum(v["balance"]["sixPoolGate"]["current"] for v in original),
            sum(v["data"]["balance"]["sixPoolGate"]["current"] for v in (debit,credit)))
        for crowded in (world(980),world(20,3590)):
            copy=deepcopy(crowded)
            with self.assertRaises(ValueError): stock.local_candidate(crowded,rows,direction="credit")
            self.assertEqual(crowded,copy)
        with self.assertRaises(ValueError): stock.local_candidate(src,[rows[0],rows[0]],direction="debit")
        with self.assertRaises(ValueError): stock.local_candidate(world(20),rows,direction="debit")
        self.assertEqual((src,dst),original)
        for result in (debit,credit):
            require_inventory(result["data"])
            self.assertFalse(result["ecologyWrites"])

    def test_local_organic_candidates_bind_original_particle_and_recheck_target_capacity(self):
        from services import shared_detritus_plan as organic
        def world(particles):
            d=data(False);b=d["balance"]
            d["ecology"]["detritus"]=deepcopy(particles)
            mass=sum(p["amount"] for p in particles)
            b["resourceLedger"]["detritusOpening"]+=mass
            b["materialLedger"]["totalOpening"]+=mass
            b["sixPoolGate"]["opening"]+=mass
            b["sixPoolGate"]["current"]+=mass
            return d
        item={"kind":"feces","amount":3,"pos":{"$vec2":[1250,250]}}
        other={"kind":"detritus","amount":2,"pos":{"$vec2":[600,350]}}
        src,dst=world([item]),world([other])
        before=deepcopy((src,dst))
        rows=[organic.particle(item,0,0)]
        debit=organic.local_candidate(src,rows,source_index=0,direction="debit")
        credit=organic.local_candidate(dst,rows,source_index=0,direction="credit")
        self.assertEqual(debit["data"]["ecology"]["detritus"],[])
        self.assertEqual(credit["data"]["ecology"]["detritus"],[other,rows[0]["arrival"]])
        self.assertAlmostEqual(sum(v["balance"]["sixPoolGate"]["current"] for v in before),
            sum(v["data"]["balance"]["sixPoolGate"]["current"] for v in (debit,credit)))
        with self.assertRaises(ValueError):
            organic.local_candidate(world([other]),rows,source_index=0,direction="debit")
        # An unrelated earlier pool entry may shift an unchanged particle.
        shifted=world([other,item])
        with self.assertRaises(ValueError):
            organic.local_candidate(shifted,rows,source_index=0,direction="debit")
        relocated=organic.local_candidate(shifted,rows,source_index=0,direction="debit",allow_reindex=True)
        self.assertEqual(relocated["data"]["ecology"]["detritus"],[other])
        require_inventory(relocated["data"])
        with self.assertRaises(ValueError):
            organic.local_candidate(world([other,item,item]),rows,source_index=0,direction="debit",allow_reindex=True)
        changed=deepcopy(item);changed["amount"]=2.9
        with self.assertRaises(ValueError):
            organic.local_candidate(world([other,changed]),rows,source_index=0,direction="debit",allow_reindex=True)
        duplicate_claim=[organic.particle(item,0,0),organic.particle(item,1,0)]
        with self.assertRaises(ValueError):
            organic.local_candidate(shifted,duplicate_claim,source_index=0,direction="debit",allow_reindex=True)
        altered=deepcopy(rows);altered[0]["arrival"]["pos"]["$vec2"][0]=100
        with self.assertRaises(ValueError):
            organic.local_candidate(dst,altered,source_index=0,direction="credit")
        with self.assertRaises(ValueError):
            organic.local_candidate(dst,rows+rows,source_index=0,direction="credit")
        crowded=world([other]*organic.MAX_PARTICLES)
        with self.assertRaises(ValueError):
            organic.local_candidate(crowded,rows,source_index=0,direction="credit")
        self.assertEqual((src,dst),before)
        for result in (debit,credit):
            require_inventory(result["data"])
            self.assertFalse(result["ecologyWrites"])


    def test_stock_batch_persistent_arbitration_and_settlement(self):
        from services import shared_stock_plan as stock
        for i,w in enumerate(self.worlds):
            store=WorldStore(w)
            try:
                d=store.load()["data"];b=d["balance"]
                for k in stock.RESOURCE: b["resourceLedger"].setdefault(k,0)
                for k in stock.MATERIAL: b["materialLedger"].setdefault(k,0)
                mass=100 if i==0 else 20
                b["stocks"]["krill"]=mass
                b["resourceLedger"]["stockOpening"]+=mass
                b["materialLedger"]["totalOpening"]+=mass
                b["sixPoolGate"]["opening"]+=mass
                b["sixPoolGate"]["current"]+=mass
                b.update(stockImported=0,importWindow=0,importUsed=0)
                store.save(d,now=1000)
            finally: store.close()
        self.before=[self.read(i) for i in range(2)]
        requests=[{"id":"b"*64,"stock":"krill","amount":70},
                  {"id":"a"*64,"stock":"krill","amount":60}]
        def stage(i,rows):
            return escrow.stage_stock(self.worlds[i],*self.before,REPO,rows,self.keys[i],self.pins,
                source_index=0,owners=self.owners,epochs=self.epochs,request=self.request,
                confirm=offline.CONFIRM,now=1001)
        a=stage(0,requests);b=stage(1,list(reversed(requests)))
        self.assertEqual(a["body"],b["body"])
        self.assertEqual(a["body"]["resourceKind"],"water_column_stock")
        self.assertEqual(a["body"]["mass"],60)
        self.assertEqual(a["body"]["receipts"][1]["reason"],"insufficient_source")
        with self.assertRaises(ValueError): self.stage(0)
        debit=self.apply(0,b["prepared"])
        self.assertEqual(self.read(0)["data"]["balance"]["stocks"]["krill"],40)
        self.assertEqual(self.read(1),self.before[1])
        credit=self.apply(1,debit["receipt"])
        self.assertEqual(credit,self.apply(1,debit["receipt"]))
        self.assertEqual(self.read(1)["data"]["balance"]["stocks"]["krill"],80)
        ack=self.settle(0,credit["receipt"])
        self.assertTrue(self.settle(1,ack["settlement"])["settled"])
        after=[self.read(i) for i in range(2)]
        self.assertAlmostEqual(sum(s["data"]["balance"]["sixPoolGate"]["current"] for s in self.before),
                               sum(s["data"]["balance"]["sixPoolGate"]["current"] for s in after))
        for i in range(2):
            require_inventory(after[i]["data"])
            for k in ("world","life","ecology","regionalEnvironment"):
                self.assertEqual(after[i]["data"][k],self.before[i]["data"][k])


    def test_detritus_particle_preserves_kind_and_explicit_export(self):
        store=WorldStore(self.worlds[0])
        try:
            d=store.load()["data"]
            d["ecology"]["detritus"]=[{"kind":"feces","amount":3,"pos":{"$vec2":[1250,250]}}]
            b=d["balance"]
            b["resourceLedger"]["detritusOpening"]+=3
            b["materialLedger"]["totalOpening"]+=3
            b["sixPoolGate"]["opening"]+=3
            b["sixPoolGate"]["current"]+=3
            store.save(d,now=1000)
        finally: store.close()
        self.before=[self.read(i) for i in range(2)]
        def stage(i,index=0):
            return escrow.stage_detritus(self.worlds[i],*self.before,REPO,index,self.keys[i],self.pins,
                source_index=0,owners=self.owners,epochs=self.epochs,request=self.request,
                confirm=offline.CONFIRM,now=1001)
        with self.assertRaises(ValueError): stage(0,1)
        a=stage(0);b=stage(1)
        self.assertEqual(a["body"],b["body"])
        self.assertEqual(a["body"]["particle"]["kind"],"feces")
        debit=self.apply(0,b["prepared"])
        self.assertEqual(self.read(0)["data"]["ecology"]["detritus"],[])
        self.assertEqual(self.read(1),self.before[1])
        credit=self.apply(1,debit["receipt"])
        self.assertEqual(credit,self.apply(1,debit["receipt"]))
        ack=self.settle(0,credit["receipt"])
        self.assertTrue(self.settle(1,ack["settlement"])["settled"])
        x,y=[self.read(i)["data"] for i in range(2)]
        self.assertEqual(y["ecology"]["detritus"],[{"kind":"feces","amount":3,"pos":{"$vec2":[24.0,250.0]}}])
        self.assertEqual(x["balance"]["resourceLedger"]["detritusExported"],3)
        for k in ("detritusScavenged","detritusMineralized","detritusOverflow"):
            self.assertEqual(x["balance"]["resourceLedger"][k],self.before[0]["data"]["balance"]["resourceLedger"][k])
        for d in (x,y): require_inventory(d)
        self.assertAlmostEqual(x["balance"]["sixPoolGate"]["current"]+y["balance"]["sixPoolGate"]["current"],
            sum(s["data"]["balance"]["sixPoolGate"]["current"] for s in self.before))


    def test_detritus_batch_is_atomic_and_order_independent(self):
        from services import shared_detritus_plan as organic
        store=WorldStore(self.worlds[0])
        try:
            d=store.load()["data"]
            d["ecology"]["detritus"]=[{"kind":"feces","amount":3,"pos":{"$vec2":[1250,250]}},
                {"kind":"detritus","amount":4,"pos":{"$vec2":[1240,350]}},
                {"kind":"detritus","amount":2,"pos":{"$vec2":[600,350]}}]
            b=d["balance"]
            b["resourceLedger"]["detritusOpening"]+=9
            b["materialLedger"]["totalOpening"]+=9
            b["sixPoolGate"]["opening"]+=9
            b["sixPoolGate"]["current"]+=9
            store.save(d,now=1000)
        finally: store.close()
        self.before=[self.read(i) for i in range(2)]
        def stage(i,indices):
            return escrow.stage_detritus_batch(self.worlds[i],*self.before,REPO,indices,self.keys[i],self.pins,
                source_index=0,owners=self.owners,epochs=self.epochs,request=self.request,
                confirm=offline.CONFIRM,now=1001)
        for invalid in ([0,0],[0,2],[0,3],[],[True]):
            with self.assertRaises(ValueError): stage(0,invalid)
        self.assertEqual([self.read(i) for i in range(2)],self.before)
        fence.require_startable(self.worlds[0])
        a=stage(0,[1,0]);b=stage(1,[0,1])
        self.assertEqual(a["body"],b["body"])
        self.assertEqual(a["body"]["mass"],7)
        self.assertEqual([p["kind"] for p in a["body"]["particles"]],["feces","detritus"])
        debit=self.apply(0,b["prepared"])
        self.assertEqual(len(self.read(0)["data"]["ecology"]["detritus"]),1)
        credit=self.apply(1,debit["receipt"])
        self.assertEqual(credit,self.apply(1,debit["receipt"]))
        ack=self.settle(0,credit["receipt"])
        self.assertTrue(self.settle(1,ack["settlement"])["settled"])
        x,y=[self.read(i)["data"] for i in range(2)]
        self.assertEqual(x["balance"]["resourceLedger"]["detritusExported"],7)
        self.assertEqual([r["amount"] for r in y["ecology"]["detritus"]],[3,4])
        for data in (x,y): require_inventory(data)


    def test_settled_resource_independent_release_retains_rollback_barrier(self):
        from services import shared_resource_release as resource, shared_independent_release as release
        from copy import deepcopy
        def issue(i):
            return resource.issue(self.worlds[i],self.request,self.keys[i],self.pins,confirm=offline.CONFIRM)
        self.stage(0);target=self.stage(1)
        with self.assertRaises(ValueError): issue(0)
        debit=self.apply(0,target["prepared"]);credit=self.apply(1,debit["receipt"])
        with self.assertRaises(ValueError): issue(1)
        ack=self.settle(0,credit["receipt"])
        self.settle(1,ack["settlement"])
        for i in range(2):
            permit=issue(i)
            self.assertEqual(permit,issue(i))
            self.assertEqual(fence.require_startable(self.worlds[i],independent_release=True),permit)
            with self.assertRaises(ValueError): fence.require_startable(self.worlds[i])
            with self.assertRaises(ValueError): require_no_shared_reservation(self.worlds[i]/"world.sqlite3")
            store=WorldStore(self.worlds[i])
            try:
                opening=store.load();data=deepcopy(opening["data"])
                with self.assertRaises(ValueError): store.save(data)
                sid=store.save(data,expected_head=opening["snapshotId"])
                self.assertGreater(sid,opening["snapshotId"])
                self.assertEqual(release.guard(store.root,store.db),permit)
                with store.db:
                    store.db.execute("DELETE FROM snapshots WHERE id=?",(sid,))
                    store.db.execute("UPDATE metadata SET value=? WHERE key='last_snapshot'",(str(opening["snapshotId"]),))
                with self.assertRaises(ValueError): release.guard(store.root,store.db)
            finally: store.close()
