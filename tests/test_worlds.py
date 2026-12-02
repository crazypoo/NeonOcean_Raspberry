import tempfile
import unittest
import uuid
from pathlib import Path
from services.worlds import Worlds
from services.world_store import WorldStore
from services.bootstrap import token
from test_world_store import sample

CONFIG={"catalogVersion":1,"oceanId":"pacific","biomeId":"pacific_reef","mode":"pet","timeScale":30,"acceptProvisional":True}

class MultiWorldTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.w=Worlds(self.root)
        self.store=WorldStore(self.root)
        self.addCleanup(self.store.close)
        data=sample(87)
        data["world"]["habitat_policy"]="free"
        data["world"]["creatures"][0]["thermal_acclimation"]=0.25
        self.store.save(data)
    def create(self):
        rid=str(uuid.uuid4())
        cmd={"op":"world_create","requestId":rid,"revision":self.w.read()["revision"],"config":CONFIG,"previewToken":token(CONFIG)}
        self.w.command(cmd)
        self.assertEqual(self.w.read()["active"],"legacy")
        self.assertEqual(self.w.command(cmd)["pending"]["requestId"],rid)
        self.assertEqual(self.w.activate("legacy"),rid)
        root=self.w.world_root(rid)
        self.assertTrue((root/"bootstrap-request.json").exists())
        return rid
    def test_activation_epoch_renewal_survives_restart(self):
        initial=self.w.context()
        revision=self.w.read()["revision"]
        current=self.w.renew_activation()
        self.assertEqual(revision,self.w.read()["revision"])
        self.assertGreater(current["worldEpoch"],initial["worldEpoch"])
        self.assertEqual(Worlds(self.root).context(),current)
        with self.assertRaises(ValueError): self.w.require_context(initial)
        self.w.require_context(current)

    def test_isolation_and_switch(self):
        rid=self.create()
        target=WorldStore(self.w.world_root(rid))
        try:
            data=sample(22)
            data["world"]["habitat_policy"]="fantasy"
            data["world"]["creatures"][0]["thermal_acclimation"]=-0.75
            target.save(data)
            self.w.finish(rid,True)
            self.assertEqual(self.w.snapshot("legacy")["data"]["world"]["creatures"][0]["health"],87)
            self.assertEqual(self.w.snapshot(rid)["data"]["world"]["creatures"][0]["health"],22)
            cmd={"op":"world_switch","requestId":str(uuid.uuid4()),"revision":self.w.read()["revision"],"worldId":"legacy"}
            self.w.command(cmd)
            self.assertEqual(self.w.activate(rid),"legacy")
            self.w.finish("legacy",True)
            self.assertEqual(Worlds(self.root).read()["active"],"legacy")
            legacy=self.w.snapshot("legacy")["data"]["world"]
            other=self.w.snapshot(rid)["data"]["world"]
            self.assertEqual((legacy["habitat_policy"],legacy["creatures"][0]["thermal_acclimation"]),("free",0.25))
            self.assertEqual((other["habitat_policy"],other["creatures"][0]["thermal_acclimation"]),("fantasy",-0.75))
            self.assertEqual(self.w.command(cmd)["last"]["state"],"completed")
            self.assertEqual(self.w.snapshot(rid)["data"]["world"]["creatures"][0]["health"],22)
        finally: target.close()
    def test_cognition_isolation_across_durable_and_live_switch(self):
        import copy
        import struct
        def section(kind, strength):
            return {"version":2,"clock":struct.pack("<d",0.0).hex(),
                    "rows":{sample()["world"]["creatures"][0]["uuid"]:{
                        kind+":4":{"kind":kind,"region":4,"at":struct.pack("<d",0.0).hex(),
                                   "tick":"0","count":1,"strength":struct.pack("<d",strength).hex()}}}}
        first=sample(87)
        first["cognition"]=section("danger",0.8123456789012345)
        first_head=self.store.save(first)
        rid=self.create()
        target=WorldStore(self.w.world_root(rid))
        try:
            second=sample(42)
            second["cognition"]=section("food",0.2123456789012345)
            second_head=target.save(second)
            self.w.finish(rid,True)
            before=self.w.context()
            cmd={"op":"world_switch","requestId":str(uuid.uuid4()),"revision":self.w.read()["revision"],"worldId":"legacy"}
            self.w.command(cmd)
            heads={"legacy":first_head,rid:second_head}
            self.w.activate_live(rid,cmd,self.w.read()["revision"],heads)
            self.w.finish("legacy",False)
            self.assertEqual(self.w.read()["active"],rid)
            self.assertGreater(self.w.context()["worldEpoch"],before["worldEpoch"])
            with self.assertRaises(ValueError): self.w.require_context(before)
            self.assertEqual(self.w.snapshot("legacy")["data"]["cognition"],first["cognition"])
            self.assertEqual(self.w.snapshot(rid)["data"]["cognition"],second["cognition"])
            cmd=dict(cmd,requestId=str(uuid.uuid4()),revision=self.w.read()["revision"])
            self.w.command(cmd)
            self.assertEqual(self.w.activate(rid),"legacy")
            self.w.finish("legacy",True)
            changed=copy.deepcopy(first)
            changed["cognition"]=section("visit",0.5)
            self.store.save(changed,expected_head=first_head)
            self.assertEqual(Worlds(self.root).snapshot(rid)["data"]["cognition"],second["cognition"])
            self.assertEqual(Worlds(self.root).snapshot("legacy")["data"]["cognition"],changed["cognition"])
            self.assertEqual(self.w.snapshot(rid)["snapshotId"],second_head)
        finally:
            target.close()

    def test_context_and_archive_are_revision_fenced(self):
        old=self.w.context()
        rid=self.create()
        with self.assertRaises(ValueError): self.w.require_context(old)
        target=WorldStore(self.w.world_root(rid))
        try: target.save(sample(42))
        finally: target.close()
        with self.assertRaises(ValueError): self.w.require_context(self.w.context())
        self.w.finish(rid,True)
        self.w.require_context(self.w.context(),rid)
        with self.assertRaises(ValueError): self.w.require_context(old,rid)
        switch={"op":"world_switch","requestId":str(uuid.uuid4()),"revision":self.w.read()["revision"],"worldId":"legacy"}
        self.w.command(switch); self.w.activate(rid); self.w.finish("legacy",True)
        with self.assertRaises(ValueError): self.w.require_context(old,"legacy")
        archive={"op":"world_archive","worldId":rid,"revision":self.w.read()["revision"],"requestId":str(uuid.uuid4())}
        listing=self.w.command(archive)
        self.assertEqual([x["id"] for x in listing["archivedWorlds"]],[rid])
        self.assertEqual(len(listing["worlds"]),1)
        self.assertTrue((self.w.world_root(rid)/"world.sqlite3").exists())
        self.assertEqual(self.w.command(archive)["revision"],listing["revision"])
        with self.assertRaises(ValueError): self.w.command(dict(archive,worldId="legacy"))
        restored=self.w.command({"op":"world_restore","worldId":rid,"revision":listing["revision"],"requestId":str(uuid.uuid4())})
        self.assertEqual(len(restored["worlds"]),2)
        self.assertEqual(self.w.snapshot(rid)["data"]["world"]["creatures"][0]["health"],42)
        self.assertEqual(self.w.snapshot("legacy")["data"]["world"]["creatures"][0]["health"],87)
    def test_failed_destination_preserves_source(self):
        rid=self.create()
        self.w.finish(rid,False)
        self.assertEqual(self.w.read()["active"],"legacy")
        self.assertEqual(self.w.read()["last"]["state"],"failed")
        self.assertEqual(self.w.snapshot("legacy")["data"]["world"]["creatures"][0]["health"],87)
        self.assertIn(rid,self.w.read()["worlds"])
    def test_stale_revision_and_unsupported(self):
        with self.assertRaises(ValueError): self.w.command({"op":"world_switch","requestId":str(uuid.uuid4()),"revision":5,"worldId":"legacy"})
        c=dict(CONFIG,oceanId="arctic",biomeId="arctic_deep")
        self.assertTrue(self.w.command({"op":"world_preview","config":c})["ready"])
        with self.assertRaises(ValueError): self.w.command({"op":"world_create","requestId":str(uuid.uuid4()),"revision":999,"config":c,"previewToken":token(c)})
        self.assertEqual(self.w.read()["active"],"legacy")

    def test_background_policy_does_not_claim_execution(self):
        rid=self.create()
        target=WorldStore(self.w.world_root(rid))
        try: target.save(sample(42))
        finally: target.close()
        self.w.finish(rid,True)
        legacy=next(r for r in self.w.summary()["worlds"] if r["id"]=="legacy")
        self.assertEqual(legacy["backgroundV1"]["state"],"sleeping")
        before=self.w.snapshot("legacy")["snapshotId"]
        cmd={"op":"world_background","worldId":"legacy","policy":"continue","revision":self.w.read()["revision"],"requestId":str(uuid.uuid4())}
        listing=self.w.command(cmd)
        row=next(r for r in listing["worlds"] if r["id"]=="legacy")
        self.assertEqual(row["backgroundV1"],{"version":1,"policy":"continue","state":"limited","reason":"validation_required"})
        self.assertEqual(self.w.command(cmd)["revision"],listing["revision"])
        self.assertEqual(self.w.snapshot("legacy")["snapshotId"],before)
        self.assertEqual(Worlds(self.root).summary()["lastMaintenance"]["policy"],"continue")
        with self.assertRaises(ValueError): self.w.command(dict(cmd,policy="sleep"))
        with self.assertRaises(ValueError): self.w.command(dict(cmd,requestId=str(uuid.uuid4()),worldId=rid,revision=listing["revision"]))

    def test_switch_rejects_recovered_destination_before_activation(self):
        rid=self.create()
        target=WorldStore(self.w.world_root(rid))
        try: target.save(sample(42))
        finally: target.close()
        self.w.finish(rid,True)
        head=self.store.save(sample(85))
        cmd={"op":"world_switch","requestId":str(uuid.uuid4()),"revision":self.w.read()["revision"],"worldId":"legacy"}
        self.w.command(cmd)
        with self.store.db:
            self.store.db.execute("UPDATE snapshots SET digest='bad' WHERE id=?",(head,))
        with self.assertRaisesRegex(ValueError,"destination head"): self.w.activate(rid)
        self.assertEqual(self.w.read()["active"],rid)
        self.w.fail_pending(rid)
        self.assertEqual(self.w.read()["last"]["state"],"failed")
        with self.assertRaisesRegex(ValueError,"world switch blocked"): self.w.command(dict(cmd,requestId=str(uuid.uuid4()),revision=self.w.read()["revision"]))

    def test_live_activation_pins_two_heads_and_rolls_back(self):
        rid=self.create()
        target=WorldStore(self.w.world_root(rid))
        try:
            target.save(sample(42))
            self.w.finish(rid,True)
            cmd={"op":"world_switch","requestId":str(uuid.uuid4()),"revision":self.w.read()["revision"],"worldId":"legacy"}
            self.w.command(cmd)
            state=self.w.read()
            heads={key:self.w.snapshot(key)["snapshotId"] for key in (rid,"legacy")}
            stale=dict(heads,legacy=heads["legacy"]+1)
            with self.assertRaises(ValueError): self.w.activate_live(rid,cmd,state["revision"],stale)
            self.assertEqual(self.w.read()["active"],rid)
            with self.assertRaises(ValueError): self.w.activate_live(rid,cmd,state["revision"]-1,heads)
            before=self.w.context()
            activated=self.w.activate_live(rid,cmd,state["revision"],heads)
            self.assertEqual(activated["active"],"legacy")
            self.assertEqual(activated["last"]["state"],"activating")
            with self.assertRaises(ValueError): self.w.require_context(self.w.context())
            self.w.finish("legacy",False)
            self.assertEqual(self.w.read()["active"],rid)
            self.assertEqual(self.w.read()["last"]["state"],"failed")
            self.assertGreater(self.w.context()["worldEpoch"],before["worldEpoch"])
            self.assertEqual({key:self.w.snapshot(key)["snapshotId"] for key in heads},heads)
        finally: target.close()
