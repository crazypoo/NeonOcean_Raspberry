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
        self.store.save(sample(87))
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
    def test_isolation_and_switch(self):
        rid=self.create()
        target=WorldStore(self.w.world_root(rid))
        try:
            target.save(sample(22))
            self.w.finish(rid,True)
            self.assertEqual(self.w.snapshot("legacy")["data"]["world"]["creatures"][0]["health"],87)
            self.assertEqual(self.w.snapshot(rid)["data"]["world"]["creatures"][0]["health"],22)
            cmd={"op":"world_switch","requestId":str(uuid.uuid4()),"revision":self.w.read()["revision"],"worldId":"legacy"}
            self.w.command(cmd)
            self.assertEqual(self.w.activate(rid),"legacy")
            self.w.finish("legacy",True)
            self.assertEqual(Worlds(self.root).read()["active"],"legacy")
            self.assertEqual(self.w.command(cmd)["last"]["state"],"completed")
            self.assertEqual(self.w.snapshot(rid)["data"]["world"]["creatures"][0]["health"],22)
        finally: target.close()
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
