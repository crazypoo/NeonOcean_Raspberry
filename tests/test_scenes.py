import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from services.scenes import Scenes, Conflict, HEADER, BEGIN, DATA, ACK, PAGE, OK, OFFSET, CONFLICT, BUSY
from services.scene_schema import validate_scene
from services.neonpack import Registry, verify_pack
from services.ota import OTA, BEGIN_FRAME, HEADER as OTA_HEADER, ACK_FRAME, VERIFY, INSTALL, QUERY, VERIFIED, INSTALLED, FAILED, SELECT_CATALOG_FRAME, SELECT_CATALOG, species_key
from tools.build_neonpack import build

class SceneTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.now=1000
        self.scenes=Scenes(self.root/"scenes",self.root/"ota",lambda:self.now)

    def cmd(self,op,**kwargs):
        return self.scenes.command({"op":op,"revision":self.scenes.state["revision"],**kwargs})

    def test_world_scoped_scene_and_setting(self):
        from services.worlds import Worlds
        from unittest.mock import patch
        self.scenes.worlds=Worlds(self.root/"world")
        self.scenes.settings=lambda kind,frame: bytes([1,2,3]) if frame is None else frame
        with patch.dict("os.environ",{"NEONOCEAN_WORLD_ID":"legacy"}):
            first=self.scenes.command({"op":"list"})
            context={k:first[k] for k in ("worldId","worldEpoch")}
            self.assertEqual(self.scenes.command({"op":"world_setting","kind":"mode"})["worldEpoch"],context["worldEpoch"])
            command={"op":"activate","id":"classic","revision":first["revision"]}
            with self.assertRaises(Conflict): self.scenes.command(command)
            self.scenes.worlds.renew_activation()
            with self.assertRaises(Conflict): self.scenes.command(dict(command,**context))
            with self.assertRaises(ValueError): self.scenes.command(dict(context,op="world_setting",kind="mode",frame="01010100000000"))
            current=self.scenes.worlds.context()
            reply=self.scenes.command(dict(command,**current))
            self.assertEqual(reply["active"],"classic")
            self.assertEqual(reply["worldEpoch"],current["worldEpoch"])
            self.assertEqual(self.scenes.command(dict(current,op="world_setting",kind="mode",frame="01010100000000"))["status"],"01010100000000")

    def test_population_command_validation_and_scene_revision(self):
        class Engine:
            def __init__(self):
                self.calls=[]
            def population(self,cmd):
                self.calls.append(dict(cmd))
                if cmd.get("resourceVersion")=="": return {"ok":False,"error":"species_unavailable"}
                return {"ok":True,"revision":1,"affected":[]}
        engine=Engine()
        self.scenes.engine=engine
        self.assertTrue(self.scenes.command({"op":"population_catalog"})["ok"])
        self.assertTrue(self.scenes.command({"op":"population_catalog","after":"orca"})["ok"])
        self.assertTrue(self.scenes.command({"op":"population_catalog","speciesId":"orca"})["ok"])
        self.assertTrue(self.scenes.command({"op":"population_catalog","filters":{"query":"虎鲸","matchingIds":["orca"],"availableOnly":True}})["ok"])
        for filters in ({"availableOnly":1},{"matchingIds":["orca","orca"]},{"unknown":True},{"query":"x"*65}):
            with self.assertRaises(ValueError): self.scenes.command({"op":"population_catalog","filters":filters})
        with self.assertRaises(ValueError):
            self.scenes.command({"op":"population_catalog","speciesId":"orca","after":"orca"})
        with self.assertRaises(ValueError):
            self.scenes.command({"op":"population_add","speciesId":"orca","count":True,"revision":0,"request":"00000000-0000-4000-8000-000000000001"})
        with self.assertRaises(ValueError):
            self.scenes.command({"op":"population_remove","speciesId":"orca","uuid":"bad","revision":0,"request":"00000000-0000-4000-8000-000000000001"})
        self.assertTrue(self.scenes.command({"op":"population_add","speciesId":"orca","count":1,"revision":0,"request":"00000000-0000-4000-8000-000000000001"})["ok"])
        self.assertEqual(self.scenes.command({"op":"population_add","speciesId":"untrusted_fish","count":1,"revision":0,"request":"00000000-0000-4000-8000-000000000002"})["error"],"species_unavailable")
        self.assertEqual(self.scenes.state["revision"],0)
        self.assertEqual(len(engine.calls),6)
        self.assertEqual(engine.calls[-1]["resourceVersion"],"")
        policy={"op":"population_policy","policy":"free","revision":1,"request":"00000000-0000-4000-8000-000000000002"}
        self.assertTrue(self.scenes.command(policy.copy())["ok"])
        self.assertEqual(engine.calls[-1],policy)
        with self.assertRaises(ValueError): self.scenes.command(dict(policy,policy="anything"))
        with self.assertRaises(ValueError): self.scenes.command(dict(policy,revision=True))
        self.assertEqual(self.scenes.state["revision"],0)

    def test_scoped_population_receipt_and_cross_world_rejection(self):
        import hashlib
        from services.worlds import Worlds
        from services.world_store import WorldStore
        from test_world_store import sample
        from unittest.mock import patch
        class Engine:
            def __init__(self): self.calls=[]
            def population(self,cmd):
                self.calls.append(dict(cmd))
                return {"ok":True,"revision":1,"affected":[]}
        worlds=Worlds(self.root/"world")
        self.scenes.worlds=worlds
        self.scenes.engine=Engine()
        store=WorldStore(worlds.root)
        self.addCleanup(store.close)
        data=sample()
        store.save(data)
        owner="owner-test"
        with patch.dict("os.environ",{"NEONOCEAN_WORLD_ID":"legacy"}):
            ctx=worlds.context()
            cmd={"op":"population_policy","request":"00000000-0000-4000-8000-000000000001","revision":0,"policy":"free"}
            self.assertEqual(self.scenes.command(cmd.copy(),owner=owner)["error"],"world_context_required")
            self.assertEqual(self.scenes.command(dict(cmd,**dict(ctx,worldEpoch=9)),owner=owner)["error"],"world_context_changed")
            self.assertFalse(self.scenes.engine.calls)
            result=self.scenes.command(dict(cmd,**ctx),owner=owner)
            self.assertEqual(result["worldEpoch"],0)
            fp=self.scenes.engine.calls[-1]
            self.assertEqual(fp["ownerHash"],hashlib.sha256(owner.encode()).hexdigest())
            data["world"]["population_revision"]=1
            data["world"]["population_receipts"]={cmd["request"]:{"fingerprint":fp,"reply":{"ok":True,"revision":1,"affected":[]}}}
            store.save(data)
            read={"op":"population_receipt","request":cmd["request"],**ctx}
            self.assertTrue(self.scenes.command(read.copy(),owner=owner)["ok"])
            self.assertEqual(self.scenes.command(read.copy(),owner="other")["error"],"receipt_unknown")
            self.assertEqual(len(self.scenes.engine.calls),1)
    def test_microhabitat_metadata(self):
        from copy import deepcopy
        from services.scene_schema import patch_scene
        scene=deepcopy(self.scenes.presets["mixed_ocean"])
        scene["schemaVersion"]=2
        scene["ecology"]={k:1 for k in ("lightFactor","currentFactor","reefGrowthFactor","sedimentTrapFactor","vegetationGrowthFactor","erosionFactor")}
        scene["microhabitat"]={"version":1,"substrates":[{"region":19,"kind":"sand"}],"shelters":[{"id":"cave_1","entrance":5,"slots":1}]}
        self.assertEqual(validate_scene(scene),scene)
        self.assertNotIn("microhabitat",patch_scene(scene,{"schemaVersion":1}))
        for key, invalid in (("version",2),("substrates",[{"region":24,"kind":"sand"}]),("substrates",[{"region":1,"kind":"sand"},{"region":1,"kind":"rock"}]),("shelters",[{"id":"missing","entrance":5,"slots":1}]),("shelters",[{"id":"cave_1","entrance":5,"slots":True}])):
            bad=deepcopy(scene)
            bad["microhabitat"][key]=invalid
            with self.assertRaises(ValueError):
                validate_scene(bad)

    def test_presets_and_validation(self):
        self.assertEqual(len(self.scenes.catalog()),7)
        bad=self.scenes.presets["classic"].copy()
        bad["visual"]=dict(bad["visual"],bubbles=10000)
        with self.assertRaises(ValueError):
            validate_scene(bad)
        with self.assertRaises(ValueError):
            self.cmd("patch",id="classic",patch={"visual":{"glow":0}})
        self.assertEqual(self.scenes.state["revision"],0)
        scene=dict(self.scenes.presets["classic"],id="needs_resource",population={"unknown_fish":3})
        self.cmd("save",scene=scene)
        self.assertEqual(self.scenes.command({"op":"get","id":"needs_resource"})["missingSpecies"],["unknown_fish"])

    def test_scene_mutation_uses_persisted_world_capacity(self):
        # The process default is intentionally smaller than the saved world's
        # profile.  Editing must follow the world snapshot, not the launch env.
        class Worlds:
            def __init__(self, profile):
                self.profile=profile
            def context(self):
                return {"worldId":"legacy","worldEpoch":0}
            def snapshot(self, key):
                return {"snapshotId":1,"data":{
                    "bootstrap":{"config":{"worldCapacity":self.profile},
                                  "runtimeCapacity":self.profile}}}
            def require_context(self, cmd, session_world=None):
                return None
            def transitioning(self):
                return False
        large=dict(self.scenes.presets["classic"],id="large_scene",population={"neon_fish":150})
        self.scenes.worlds=Worlds(200)
        self.scenes.command({"op":"save","revision":0,"worldId":"legacy","worldEpoch":0,"scene":large})
        self.assertEqual(self.scenes.state["custom"]["large_scene"]["population"]["neon_fish"],150)
        listed=self.scenes.command({"op":"get","id":"large_scene"})
        self.assertEqual(listed["scene"]["population"]["neon_fish"],150)

        self.scenes=Scenes(self.root/"small-scenes",self.root/"ota",lambda:self.now)
        self.scenes.worlds=Worlds(100)
        with self.assertRaisesRegex(ValueError,"number out of range"):
            self.scenes.command({"op":"save","revision":0,"worldId":"legacy","worldEpoch":0,"scene":large})

    def test_revision_preview_patch_schedule_restart(self):
        self.cmd("clone",id="classic",newId="my_scene",name="My Scene")
        self.cmd("patch",id="my_scene",patch={"visual":{"glow":1.4},"environment":{"currentX":12}})
        self.assertEqual(self.scenes.catalog()["my_scene"]["visual"]["glow"],1.4)
        with self.assertRaises(Conflict):
            self.scenes.command({"op":"activate","id":"my_scene","revision":0})
        self.cmd("preview",id="my_scene",patch={"visual":{"brightness":.4},"rules":{"mode":"natural"}})
        self.assertEqual(self.scenes.state["active"],"mixed_ocean")
        self.assertEqual(self.scenes.state["preview"]["until"],1030)
        self.assertEqual(self.scenes.catalog()["my_scene"]["rules"]["mode"],"pet")
        self.cmd("activate",id="my_scene")
        self.cmd("schedule",entries=[{"minute":1200,"id":"deep_ocean"},{"minute":420,"id":"my_scene"}])
        self.assertEqual(self.scenes.state["schedule"][0]["minute"],420)
        with self.assertRaises(ValueError):
            self.cmd("delete",id="my_scene")
        restored=Scenes(self.root/"scenes",self.root/"ota")
        self.assertEqual(restored.state,self.scenes.state)
        self.assertEqual(restored.command({"op":"export","id":"my_scene"})["scene"]["environment"]["currentX"],12)

    def test_fragmented_command_and_replay(self):
        s=self.scenes
        body=json.dumps({"op":"clone","revision":0,"id":"classic","newId":"custom_a"}).encode()
        self.assertEqual(ACK.unpack(s.handle("P",BEGIN.pack(1,32,9,len(body))))[3],OK)
        self.assertEqual(ACK.unpack(s.handle("P",DATA.pack(1,33,9,10)+b"a"))[3],OFFSET)
        self.assertEqual(ACK.unpack(s.handle("P",DATA.pack(1,33,9,0)+body[:12],True))[3],BUSY)
        for offset in range(0,len(body),12):
            packet=DATA.pack(1,33,9,offset)+body[offset:offset+12]
            first=s.handle("P",packet)
            self.assertEqual(ACK.unpack(first)[3],OK)
            self.assertEqual(s.handle("P",packet),first)
        execute=HEADER.pack(1,34,9)
        receipt=s.handle("P",execute)
        self.assertEqual(ACK.unpack(receipt)[3],OK)
        self.assertEqual(s.handle("P",execute),receipt)
        self.assertEqual(s.state["revision"],1)
        data=bytearray()
        while True:
            frame=s.handle("P",DATA.pack(1,36,9,len(data)))
            _,opcode,rid,total,off=PAGE.unpack_from(frame)
            self.assertEqual((opcode,rid,off),(161,9,len(data)))
            data.extend(frame[PAGE.size:])
            if len(data)>=total:
                break
        self.assertEqual(json.loads(data)["revision"],1)

    @unittest.skipUnless(shutil.which("openssl"),"OpenSSL required")
    def test_signed_scene_ota_and_rollback(self):
        key=self.root/"key.pem"
        pub=self.root/"pub.pem"
        subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(key)],check=True)
        subprocess.run(["openssl","pkey","-in",str(key),"-pubout","-out",str(pub)],check=True)
        source=Path("packages/examples/violet_trench.json")
        pack=self.root/"scene.neonpack"
        record=build(source,pack,key,pub,"1.0.0",package_type="scene")
        self.assertEqual(record["packageType"],"scene")
        ota=OTA(self.root/"ota",pub)
        self.addCleanup(ota.close)
        payload=pack.read_bytes()
        self.assertEqual(ACK_FRAME.unpack(ota.handle("P",BEGIN_FRAME.pack(1,16,7,len(payload))))[3],0)
        for offset in range(0,len(payload),100):
            packet=OTA_HEADER.pack(1,17,7)+offset.to_bytes(4,"little")+payload[offset:offset+100]
            self.assertEqual(ACK_FRAME.unpack(ota.handle("P",packet))[3],0)
        for op,expected in ((VERIFY,VERIFIED),(INSTALL,INSTALLED)):
            ota.handle("P",OTA_HEADER.pack(1,op,7))
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                phase=ACK_FRAME.unpack(ota.handle("P",OTA_HEADER.pack(1,QUERY,7)))[4]
                if phase in (expected,FAILED):
                    break
                time.sleep(.01)
            self.assertEqual(phase,expected)
        self.assertIn("violet_trench",self.scenes.catalog())
        self.assertEqual(Registry(self.root/"ota").read()["species"],{})
        self.cmd("activate",id="violet_trench")
        self.assertEqual(self.scenes.state["active"],"violet_trench")
        newer=self.root/"newer.json"
        spec=json.loads(source.read_text())
        spec["visual"]["glow"]=1.7
        spec["schemaVersion"]=2
        spec["ecology"]={"lightFactor":1.0,"currentFactor":1.0,"reefGrowthFactor":1.0,"sedimentTrapFactor":1.0,"vegetationGrowthFactor":1.0,"erosionFactor":1.0}
        spec["microhabitat"]={"version":1,"substrates":[{"region":19,"kind":"sand"}],"shelters":[]}
        newer.write_text(json.dumps(spec))
        second=self.root/"second.neonpack"
        newer_record=build(newer,second,key,pub,"1.1.0",package_type="scene")
        ota.registry.install(newer_record)
        self.assertEqual(self.scenes.catalog()["violet_trench"]["visual"]["glow"],1.7)
        self.assertEqual(self.scenes.catalog()["violet_trench"]["microhabitat"],spec["microhabitat"])
        rollback=SELECT_CATALOG_FRAME.pack(1,SELECT_CATALOG,8,species_key("violet_trench","scene"),1,0,0)
        self.assertEqual(ACK_FRAME.unpack(ota.handle("P",rollback))[3],0)
        self.assertEqual(self.scenes.catalog()["violet_trench"]["visual"]["glow"],1.3)
        select=SELECT_CATALOG_FRAME.pack(1,SELECT_CATALOG,9,species_key("violet_trench","scene"),65535,65535,65535)
        self.assertEqual(ACK_FRAME.unpack(ota.handle("P",select))[3],0)
        self.assertNotIn("violet_trench",self.scenes.catalog())
        self.assertNotEqual(species_key("violet_trench"),species_key("violet_trench","scene"))
        spec["population"]={"unknown_fish":2}
        newer.write_text(json.dumps(spec))
        with self.assertRaises(ValueError):
            build(newer,second,key,pub,"1.2.0",package_type="scene")

if __name__=="__main__":
    unittest.main()
