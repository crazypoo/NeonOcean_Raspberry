import json
import tempfile
import unittest
import uuid
from pathlib import Path
from services.bootstrap import Bootstrap, token
from services.world_store import WorldStore
from services.lan import validate_request
from services.binding import Binding
from services.ecology_settings import EcologySettings
from services.ocean_catalog import query

CONFIG={"oceanId":"pacific","biomeId":"pacific_reef","catalogVersion":1,"mode":"pet","timeScale":30,"acceptProvisional":True}

def snapshot(record=None):
    seed=query({"op":"ocean_biome","biomeId":"pacific_reef"})["biome"]["seedPopulation"] if record else {"neon_fish":1}
    creatures=[]; lineage={}
    for sid,count in seed.items():
        for _ in range(count):
            uid=str(uuid.uuid4())
            creatures.append({"uuid":uid,"spec":{"id":sid},"sex":"male","age_seconds":30,"stage":"adult","health":90,"generation":0,"protected":False})
            lineage[uid]={"uuid":uid,"children":[],"parents":[]}
    result={"schemaVersion":1,"world":{"creatures":creatures,"foods":[]},"life":{"lineage":lineage,"events":[],"pairs":[],"broods":[],"births":0,"deaths":0,"mutations":0,"mode":"pet","time_scale":30 if record else 1},"ecology":{"detritus":[],"oxygen":90,"quality":95,"nutrients":12},"territory":{"sites":[]},"social":{"relations":{}},"scene":{"active":"mixed_ocean"}}
    if record: result["bootstrap"]=dict(record,seedSpecies=list(seed))
    return result

class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        self.world=root/"world"
        self.binding=Binding(root/"binding")
        self.addCleanup(self.binding.db.close)
        self.settings=EcologySettings(root/"eco",root)
        self.b=Bootstrap(self.world,self.binding,self.settings)
        self.settings.bootstrap=self.b
        self.request=str(uuid.uuid4())
    def pair(self):
        self.binding.display("/owner",123456)
        self.binding.claim("/owner","public:AA:BB:CC:DD:EE:FF")
    def confirm(self,config=None,request=None):
        config=dict(CONFIG if config is None else config)
        return self.b.command({"op":"bootstrap_confirm","config":config,"previewToken":token(config),"requestId":request or self.request})
    def test_pair_preview_confirm_restart_and_commit(self):
        self.assertEqual(self.b.status()["state"],"uninitialized")
        with self.assertRaises(ValueError): self.confirm()
        self.pair()
        self.assertEqual(self.b.status()["state"],"paired")
        self.assertFalse(self.b.path.exists())
        preview=self.b.command({"op":"bootstrap_preview","config":CONFIG})
        self.assertTrue(preview["ready"])
        self.assertEqual(preview["state"],"configuring")
        self.assertFalse(self.b.path.exists())
        self.assertEqual(self.confirm()["state"],"generating")
        self.assertEqual(self.confirm()["requestId"],self.request)
        with self.assertRaises(ValueError): self.confirm(request=str(uuid.uuid4()))
        b2=Bootstrap(self.world,self.binding,self.settings)
        self.assertEqual(b2.status()["state"],"generating")
        store=WorldStore(self.world)
        try:
            data=snapshot(b2.pending())
            bad=snapshot(b2.pending())
            bad["life"]["time_scale"]=1
            with self.assertRaises(ValueError): store.save(bad,initial=True)
            self.assertFalse(store.load())
            sid=store.save(data,initial=True)
            self.assertEqual(b2.status()["snapshotId"],sid)
            self.assertEqual(b2.status()["state"],"running")
            self.assertEqual(self.confirm()["requestId"],self.request)
            with self.assertRaises(ValueError): store.save(data,initial=True)
            self.assertEqual(store.load()["snapshotId"],sid)
            self.assertEqual(self.settings.read_lifetime()["scale"],30)
            self.binding.reset()
            self.assertEqual(b2.status()["state"],"running")
        finally: store.close()
    def test_legacy_and_corrupt(self):
        self.pair()
        store=WorldStore(self.world)
        try:
            store.save(snapshot())
            self.assertTrue(self.b.status()["legacyWorld"])
            with self.assertRaises(ValueError): self.confirm()
            with store.db: store.db.execute("UPDATE snapshots SET digest='invalid'")
            self.assertEqual(self.b.status()["state"],"error")
            with self.assertRaises(ValueError): self.confirm()
        finally: store.close()
    def test_unsupported_and_invalid_config(self):
        self.pair()
        polar=dict(CONFIG,oceanId="arctic",biomeId="arctic_deep")
        self.assertTrue(self.b.command({"op":"bootstrap_preview","config":polar})["ready"])
        for c in (dict(polar,oceanId="pacific"),dict(CONFIG,timeScale=0),dict(CONFIG,acceptProvisional=False),dict(CONFIG,oceanId="atlantic")):
            with self.assertRaises(ValueError): self.confirm(c)
        self.assertFalse(self.b.path.exists())
    def test_lan_routes(self):
        preview={"op":"bootstrap_preview","config":CONFIG}
        confirm={"op":"bootstrap_confirm","config":CONFIG,"previewToken":token(CONFIG),"requestId":self.request}
        self.assertEqual(validate_request("scene",json.dumps(preview).encode()),preview)
        with self.assertRaises(ValueError): validate_request("scene",json.dumps(confirm).encode())
        self.assertEqual(validate_request("scene-write",json.dumps({"requestId":self.request,"command":confirm}).encode())["command"],confirm)
        self.assertEqual(validate_request("device",b'{"op":"bootstrap_status"}')["op"],"bootstrap_status")
