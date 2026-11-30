import hashlib
import json
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from services.neonpack import PackError, Registry, verify_pack
from services.ota import (OTA, HEADER, BEGIN_FRAME, SELECT_FRAME, ACK_FRAME,
    BEGIN, DATA, QUERY, VERIFY, INSTALL, CANCEL, SELECT, RECEIVING, VERIFIED,
    INSTALLED, FAILED, CANCELLED, OK, INVALID, BUSY, OFFSET, STATE, FEEDING,
    CATALOG, CATALOG_FRAME, CATALOG_HEADER, CATALOG_REPLY, SELECT_CATALOG,
    SELECT_CATALOG_FRAME, species_key)
from tools.build_neonpack import build


@unittest.skipUnless(shutil.which("openssl"), "OpenSSL is required")
class OTATests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.key = self.root / "sign.key"
        self.pub = self.root / "sign.pub"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(self.key)], check=True)
        subprocess.run(["openssl", "pkey", "-in", str(self.key), "-pubout", "-out", str(self.pub)], check=True)
        self.spec = json.loads(Path("packages/examples/rainbow_fish.json").read_text())
        self.ota = OTA(self.root / "state", self.pub)
        self.addCleanup(self.cleanup_ota)

    def cleanup_ota(self):
        if self.ota is not None:
            self.ota.close()

    def pack(self, v="1.0.0", dependencies=None, spec=None):
        path = self.root / (v + ".json")
        path.write_text(json.dumps(spec or self.spec))
        output = self.root / (v + ".neonpack")
        build(path, output, self.key, self.pub, v, dependencies)
        return output

    def send(self, raw, owner="PHONE", feeding=False):
        return ACK_FRAME.unpack(self.ota.handle(owner, raw, feeding))

    def cmd(self, op, sid=7, **kw):
        return self.send(HEADER.pack(1, op, sid), **kw)

    def begin(self, size, sid=7):
        return self.send(BEGIN_FRAME.pack(1, BEGIN, sid, size))

    def data(self, start, payload, sid=7, **kw):
        return self.send(HEADER.pack(1, DATA, sid) + struct.pack("<I", start) + payload, **kw)

    def transfer(self, path, sid=7):
        content = path.read_bytes()
        self.assertEqual(self.begin(len(content), sid)[3], OK)
        for offset in range(0, len(content), 100):
            result = self.data(offset, content[offset:offset + 100], sid)
            self.assertEqual(result[3], OK)
            self.assertEqual(result[5], min(offset + 100, len(content)))

    def wait_phase(self, desired, sid=7):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            result = self.cmd(QUERY, sid)
            if result[4] == desired:
                return result
            if result[4] == FAILED:
                self.fail("unexpected OTA failure: " + str(self.ota.state))
            time.sleep(.01)
        self.fail("OTA worker timeout")

    def install(self, path, sid=7):
        self.transfer(path, sid)
        self.assertEqual(self.cmd(VERIFY, sid)[3], OK)
        self.wait_phase(VERIFIED, sid)
        self.assertEqual(self.cmd(INSTALL, sid)[3], OK)
        return self.wait_phase(INSTALLED, sid)

    def test_v2_signed_profiles_and_v1_compatibility(self):
        v1=self.pack()
        with zipfile.ZipFile(v1) as z:
            self.assertEqual(json.loads(z.read("manifest.json"))["schemaVersion"],1)
        self.assertEqual(verify_pack(v1,self.pub)["spec"],self.spec)
        spec=dict(self.spec, lifecycle={"maturityDays":30,"lifespanDays":365,"gestationDays":3,"interBirthDays":30},
                  reproduction={"kind":"egg","habitat":"water","offspring":[1,3],"parentalCare":0.4,"singleEpisode":False,"protandry":False},
                  behavior={"aggression":0.2,"territoriality":0.8})
        path=self.pack("2.0.0",spec=spec)
        with zipfile.ZipFile(path) as z:
            m=json.loads(z.read("manifest.json"))
            self.assertEqual((m["schemaVersion"],m["minEngineVersion"]),(2,"2.0.0"))
        self.assertEqual(verify_pack(path,self.pub)["spec"],spec)
        self.install(path)

    def test_v2_rejects_invalid_profiles(self):
        from services.neonpack import validate_spec
        profiles=[
            {"lifecycle":{"maturityDays":400,"lifespanDays":365,"gestationDays":3,"interBirthDays":30}},
            {"lifecycle":{"maturityDays":30,"lifespanDays":365,"gestationDays":40,"interBirthDays":30}},
            {"behavior":{"aggression":True,"territoriality":0.5}},
            {"physiology":{"diveSeconds":120}},
            {"behavior":{"aggression":0.5,"territoriality":0.5,"script":"attack"}},
            {"reproduction":{"kind":"egg","habitat":"water","offspring":[1,3],"parentalCare":0.4,"singleEpisode":False,"protandry":False}},
        ]
        for profile in profiles:
            with self.subTest(profile=profile),self.assertRaises(PackError):
                validate_spec(dict(self.spec,**profile),self.spec["id"])

    def test_v2_extended_profiles_signed_install(self):
        spec=dict(self.spec,
                  genetics={"mutationRate":0.0,"mutationStrength":0.5,"protogyny":False},
                  social={"mutualists":["sea_anemone"],"cooperativeHunt":False},
                  migration={"localSeasonal":True},
                  habitat={"biomes":["pacific_reef"],"temperatureC":[20,30],"salinityPSU":[30,40],"depthMeters":[0,200]},
                  metabolism={"rateFactor":1.25,"assimilation":0.6,"excretionSeconds":90},
                  combat={"powerFactor":1.1,"defendGroup":True})
        path=self.pack("2.0.1",spec=spec)
        with zipfile.ZipFile(path) as z:
            manifest=json.loads(z.read("manifest.json"))
            self.assertEqual((manifest["schemaVersion"],manifest["minEngineVersion"]),(2,"2.0.0"))
        self.assertEqual(verify_pack(path,self.pub)["spec"],spec)
        self.install(path)
        from services.neonpack import validate_spec
        bad=[
            {"genetics":{"mutationRate":0.5,"mutationStrength":0.5,"protogyny":False}},
            {"genetics":{"mutationRate":0.0,"mutationStrength":0.5,"protogyny":True}},
            {"social":{"mutualists":["rainbow_fish"],"cooperativeHunt":False}},
            {"social":{"mutualists":[],"cooperativeHunt":True}},
            {"migration":{"localSeasonal":True}},
            {"substrate":{"kind":"reef","growthFactor":1,"lightRequired":True}},
            {"metabolism":{"rateFactor":1,"assimilation":1.1,"excretionSeconds":90}},
            {"combat":{"powerFactor":2,"defendGroup":True}},
        ]
        for profile in bad:
            with self.subTest(profile=profile),self.assertRaises(PackError):
                validate_spec(dict(self.spec,**profile),self.spec["id"])

    def test_v2_group_organization_signed_install(self):
        from services.neonpack import validate_spec, CAPABILITIES
        self.assertIn("authoredGroupOrganization", CAPABILITIES["features"])
        organization={"groupStyle":"leader","groupRadius":180,"careMode":"both","careRadius":150,"careStressRelief":0.3}
        social={"mutualists":[],"cooperativeHunt":False,"organization":organization}
        spec=dict(self.spec,social=social,school=True)
        path=self.pack("2.0.2",spec=spec)
        self.assertEqual(verify_pack(path,self.pub)["spec"],spec)
        self.install(path)
        validate_spec(dict(self.spec,social={"mutualists":[],"cooperativeHunt":False}),self.spec["id"])
        for key,value in [("groupStyle","unknown"),("groupRadius",261),("careMode","invincible"),("careRadius",0),("careStressRelief",1),("careRadius",True)]:
            invalid=dict(spec,social=dict(social,organization=dict(organization,**{key:value})))
            with self.subTest(key=key),self.assertRaises(PackError):
                validate_spec(invalid,self.spec["id"])
        with self.assertRaises(PackError):
            validate_spec(dict(spec,school=False),self.spec["id"])

    def test_v2_dynamic_respiration_signed_install(self):
        from services.neonpack import validate_spec, CAPABILITIES
        self.assertIn("authoredRespiration", CAPABILITIES["features"])
        aquatic=dict(self.spec,physiology={"oxygenDemandFactor":1.3,"minimumOxygen":55})
        path=self.pack("2.0.3",spec=aquatic)
        self.assertEqual(verify_pack(path,self.pub)["spec"],aquatic)
        self.install(path)
        air=dict(self.spec,shape="dolphin",physiology={"diveSeconds":90,"recoverySeconds":6,"activityMultiplier":1.5,"juvenileCapacity":0.7,"elderCapacity":0.8})
        path=self.pack("2.0.4",spec=air)
        self.assertEqual(verify_pack(path,self.pub)["spec"],air)
        validate_spec(dict(air,physiology={"diveSeconds":90}),air["id"])
        for k,v in [("recoverySeconds",0),("activityMultiplier",4),("juvenileCapacity",0.49),("elderCapacity",True),("diveSeconds",601)]:
            with self.subTest(key=k),self.assertRaises(PackError):
                validate_spec(dict(air,physiology=dict(air["physiology"],**{k:v})),air["id"])
        with self.assertRaises(PackError):
            validate_spec(dict(air,physiology={"diveSeconds":90,"recoverySeconds":6}),air["id"])
        for wrong in [dict(aquatic,shape="orca"),dict(aquatic,shape="seaweed"),dict(aquatic,physiology={"minimumOxygen":81,"oxygenDemandFactor":1}),dict(aquatic,physiology={"minimumOxygen":55,"oxygenDemandFactor":True})]:
            with self.assertRaises(PackError):
                validate_spec(wrong,wrong["id"])

    def test_v2_nursery_and_seasonal_profiles(self):
        from services.neonpack import validate_spec
        life={"maturityDays":30,"lifespanDays":365,"gestationDays":3,"interBirthDays":30}
        rep={"kind":"egg","habitat":"deep","offspring":[1,2],"parentalCare":0.7,"singleEpisode":False,"protandry":False,"seasonMask":5,"eggIncubation":"father"}
        habitat={"biomes":["indian_deep"],"temperatureC":[2,10],"salinityPSU":[30,40],"depthMeters":[200,1000]}
        spec=dict(self.spec,lifecycle=life,reproduction=rep,habitat=habitat)
        path=self.pack("2.0.5",spec=spec)
        self.assertEqual(verify_pack(path,self.pub)["spec"],spec)
        self.install(path)
        for change in ({"seasonMask":0},{"seasonMask":16},{"seasonMask":True},{"eggIncubation":"unknown"},{"habitat":"ice"},{"habitat":"freshwater"}):
            with self.subTest(change=change),self.assertRaises(PackError):
                validate_spec(dict(spec,reproduction=dict(rep,**change)),spec["id"])
        with self.assertRaises(PackError):
            validate_spec(dict(spec,habitat=dict(habitat,depthMeters=[0,150])),spec["id"])
        with self.assertRaises(PackError):
            validate_spec(dict(spec,reproduction=dict(rep,habitat="water")),spec["id"])

    def test_v2_scene_ecology_signed_install(self):
        from services.scene_schema import validate_scene, patch_scene
        scene=json.loads(Path("godot/data/scenes.json").read_text())[0]
        scene["id"]="authored_ecology"
        legacy=dict(scene)
        scene=dict(scene,schemaVersion=2,ecology={"lightFactor":1.1,"currentFactor":0.8,"reefGrowthFactor":1.5,"sedimentTrapFactor":1.2,"vegetationGrowthFactor":1.1,"erosionFactor":0.7,"primaryProductionFactor":1.2,"recyclingFactor":0.9,"foodWebFactor":1.1})
        source=self.root/"scene.json"
        source.write_text(json.dumps(scene))
        path=self.root/"scene.neonpack"
        build(source,path,self.key,self.pub,"2.0.0",package_type="scene")
        self.assertEqual(verify_pack(path,self.pub)["spec"],scene)
        with zipfile.ZipFile(path) as z:
            manifest=json.loads(z.read("manifest.json"))
            self.assertEqual((manifest["schemaVersion"],manifest["minEngineVersion"]),(2,"2.0.0"))
        self.install(path)
        self.assertEqual(patch_scene(scene,{"schemaVersion":1}),legacy)
        for key,value in [("lightFactor",0),("currentFactor",True),("reefGrowthFactor",3),("foodWebFactor",2)]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                validate_scene(dict(scene,ecology=dict(scene["ecology"],**{key:value})))

    def test_signed_package_and_payload_tamper(self):
        path = self.pack()
        record = verify_pack(path, self.pub)
        self.assertEqual(record["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        bad = self.root / "bad.neonpack"
        with zipfile.ZipFile(path) as z, zipfile.ZipFile(bad, "w") as out:
            for name in z.namelist():
                out.writestr(name, b'{}' if name == "creature.json" else z.read(name))
        with self.assertRaises(PackError):
            verify_pack(bad, self.pub)

    def test_zip_paths_and_extra_executable_rejected(self):
        path = self.pack()
        for name in ("../escape", "behavior.gd", "manifest.json"):
            bad = self.root / "bad.neonpack"
            with zipfile.ZipFile(path) as z, zipfile.ZipFile(bad, "w") as out:
                for old in z.namelist():
                    out.writestr(old, z.read(old))
                out.writestr(name, b"no")
            with self.assertRaises(PackError):
                verify_pack(bad, self.pub)

    def test_wrong_key_rejected(self):
        path = self.pack()
        other = self.root / "other.key"
        pub = self.root / "other.pub"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(other)], check=True)
        subprocess.run(["openssl", "pkey", "-in", str(other), "-pubout", "-out", str(pub)], check=True)
        with self.assertRaises(PackError):
            verify_pack(path, pub)

    def test_retained_signer_revocation_and_legacy_reverification(self):
        from services.neonpack import Registry
        record=verify_pack(self.pack(),self.pub)
        signer=record["signerFingerprint"]
        registry=Registry(self.root/"trust-registry")
        legacy={k:v for k,v in record.items() if k!="signerFingerprint"}
        registry.install(legacy)
        registry.reconcile_signers({signer})
        self.assertIsNone(registry.read()["species"]["rainbow_fish"]["active"])
        with self.assertRaises(PackError): registry.select("rainbow_fish","1.0.0",allowed={signer})
        registry.install(record)
        self.assertEqual(registry.read()["species"]["rainbow_fish"]["active"],"1.0.0")
        registry.reconcile_signers(set())
        row=registry.read()["species"]["rainbow_fish"]
        self.assertIsNone(row["active"])
        self.assertEqual(row["versions"]["1.0.0"],record)
        with self.assertRaises(PackError): registry.select("rainbow_fish","1.0.0",allowed=set())
        registry.select("rainbow_fish","1.0.0",allowed={signer})

    def test_locally_provisioned_creator_key(self):
        creator = self.root / "creator.key"
        creator_pub = self.root / "creator.pub"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(creator)], check=True)
        subprocess.run(["openssl", "pkey", "-in", str(creator), "-pubout", "-out", str(creator_pub)], check=True)
        source = self.root / "creator.json"
        source.write_text(json.dumps(dict(self.spec, id="phone_fish", count=0)))
        output = self.root / "creator.neonpack"
        build(source, output, creator, creator_pub, "1.0.0", None)
        with self.assertRaises(PackError):
            verify_pack(output, self.pub)
        self.assertEqual(verify_pack(output, self.pub, creator_pub)["speciesId"], "phone_fish")
        self.assertEqual(verify_pack(self.pack(), self.pub, creator_pub)["speciesId"], "rainbow_fish")
        self.ota.close()
        self.ota = OTA(self.root / "state", self.pub, creator_pub)
        self.install(output)

    def test_owner_creator_without_official_key(self):
        from services.binding import Binding
        from services.ota import CREATOR_CHUNK,CREATOR_COMMIT,CREATOR_REVOKE
        binding=Binding(self.root/"binding")
        self.addCleanup(binding.db.close)
        binding.db.execute("INSERT INTO phones VALUES(1,'PHONE',2)")
        binding.db.execute("INSERT INTO phones VALUES(2,'MEMBER',1)")
        binding.db.commit()
        self.ota.close()
        self.ota=OTA(self.root/"state",binding=binding)
        raw=subprocess.check_output(["openssl","pkey","-pubin","-in",str(self.pub),"-outform","DER"])[-32:]
        sid=100
        self.assertEqual(self.send(HEADER.pack(1,CREATOR_CHUNK,sid)+bytes([0])+raw[:13],owner="MEMBER")[3],STATE)
        for off in (0,13,26):
            self.assertEqual(self.send(HEADER.pack(1,CREATOR_CHUNK,sid)+bytes([off])+raw[off:off+13])[3],OK)
        self.assertEqual(self.cmd(CREATOR_COMMIT,sid)[3],OK)
        self.assertEqual(binding.creator_key("PHONE"),raw)
        self.ota.close()
        self.ota=OTA(self.root/"state",binding=binding)
        self.install(self.pack())
        self.assertEqual(self.cmd(CREATOR_REVOKE,101)[3],OK)
        self.assertIsNone(binding.creator_key("PHONE"))
        # Even a legacy manual PEM cannot silently restore revoked trust.
        self.ota.close()
        self.ota=OTA(self.root/"state",creator_public_key=self.pub,binding=binding)
        payload=self.pack("1.0.1").read_bytes()
        self.assertEqual(self.send(BEGIN_FRAME.pack(1,BEGIN,8,len(payload)),owner="MEMBER")[3],STATE)
        self.assertEqual(self.begin(len(payload),8)[3],OK)
        self.assertEqual(ACK_FRAME.unpack(self.ota.append_data("MEMBER",8,0,payload))[3],STATE)
        self.assertEqual(ACK_FRAME.unpack(self.ota.append_data("PHONE",8,0,payload))[5],len(payload))
        self.assertEqual(self.cmd(VERIFY,8)[3],OK)
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            if self.cmd(QUERY,8)[4]==FAILED: break
            time.sleep(.01)
        self.assertEqual(self.cmd(QUERY,8)[4],FAILED)
        self.assertEqual(self.cmd(CREATOR_REVOKE,102)[3],OK)
        self.assertEqual(self.cmd(QUERY,8)[4],CANCELLED)
        with self.assertRaises(ValueError): verify_pack(self.pack("1.0.1"),None)
        binding.authorize_creator("PHONE",raw)
        with self.assertRaises(ValueError): binding.authorize_creator("PHONE",bytes([1])*32)
        self.assertTrue(self.ota.reset_owner())
        binding.reset()
        self.assertEqual(binding.db.execute("SELECT count(*) FROM creator_key").fetchone()[0],0)
    def test_resume_and_duplicates(self):
        path = self.pack()
        payload = path.read_bytes()
        self.assertEqual(self.begin(len(payload))[4], RECEIVING)
        self.assertEqual(self.data(0, payload[:80])[5], 80)
        self.assertEqual(self.data(0, payload[:80])[5], 80)
        self.assertEqual(self.data(0, b"X" * 80)[3], OFFSET)
        self.assertEqual(self.data(90, b"X")[3], OFFSET)
        self.assertEqual(self.data(80, b"X", owner="OTHER")[3], STATE)
        self.assertEqual(self.data(80, payload[80:90], feeding=True)[3], FEEDING)
        self.ota.close()
        self.ota = OTA(self.root / "state", self.pub)
        self.assertEqual(self.cmd(QUERY)[5], 80)
        self.assertEqual(self.begin(len(payload))[5], 80)
        for offset in range(80, len(payload), 100):
            self.assertEqual(self.data(offset, payload[offset:offset + 100])[3], OK)
        self.assertEqual(self.cmd(VERIFY)[3], OK)
        self.wait_phase(VERIFIED)
        self.assertFalse(self.ota.registry.path.exists())
        self.assertEqual(self.cmd(INSTALL)[3], OK)
        self.wait_phase(INSTALLED)
        self.assertEqual(self.ota.registry.read()["species"]["rainbow_fish"]["active"], "1.0.0")

    def test_resource_upgrade_rollback_keeps_builtin_life_graph(self):
        from services import food_web
        graph_path=food_web.oc.DATA_ROOT/"food_web_v1.json"
        education_path=food_web.oc.DATA_ROOT/"species_education_v1.json"
        before=(graph_path.read_bytes(),education_path.read_bytes(),food_web.graph_blob())
        from services.world_store import WorldStore
        from test_world_store import sample
        world=WorldStore(self.root/"world")
        self.addCleanup(world.close)
        data=sample()
        data["world"]["habitat_policy"]="fantasy"
        data["world"]["creatures"][0]["thermal_acclimation"]=0.5
        world.save(data)
        self.install(self.pack(), 7)
        self.install(self.pack("1.1.0",spec=dict(self.spec,color="#55FFFF")),8)
        self.assertEqual(self.ota.registry.read()["species"]["rainbow_fish"]["active"],"1.1.0")
        self.assertEqual(self.send(SELECT_FRAME.pack(1,SELECT,8,1,0,0))[3],OK)
        self.assertEqual(self.ota.registry.read()["species"]["rainbow_fish"]["active"],"1.0.0")
        self.assertEqual((graph_path.read_bytes(),education_path.read_bytes(),food_web.graph_blob()),before)
        self.assertEqual(world.load()["data"],data)
        self.assertNotIn("rainbow_fish",food_web.load()["diet"])
        self.assertIsNone(food_web.individual_scope({"foodWebRevision":1},"rainbow_fish"))

    def test_install_rollback_and_deactivate(self):
        self.install(self.pack(), 7)
        newer = dict(self.spec, color="#55FFFF")
        self.install(self.pack("1.1.0", spec=newer), 8)
        registry = self.ota.registry
        self.assertEqual(registry.read()["species"]["rainbow_fish"]["active"], "1.1.0")
        frame = SELECT_FRAME.pack(1, SELECT, 8, 1, 0, 0)
        self.assertEqual(self.send(frame)[3], OK)
        revision = registry.read()["revision"]
        self.assertEqual(self.send(frame)[3], OK)
        self.assertEqual(registry.read()["revision"], revision)
        self.assertEqual(registry.read()["species"]["rainbow_fish"]["active"], "1.0.0")
        self.assertEqual(self.send(SELECT_FRAME.pack(1, SELECT, 8, 65535, 65535, 65535))[3], OK)
        self.assertIsNone(registry.read()["species"]["rainbow_fish"]["active"])

    def test_dependency_failure_keeps_old_registry(self):
        self.install(self.pack(), 7)
        before = self.ota.registry.path.read_bytes()
        self.transfer(self.pack("1.1.0", {"missing_species": "1.0.0"}), 8)
        self.assertEqual(self.cmd(VERIFY, 8)[3], OK)
        deadline = time.monotonic() + 8
        while self.cmd(QUERY, 8)[4] != FAILED and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(self.cmd(QUERY, 8)[4], FAILED)
        self.assertEqual(self.ota.registry.path.read_bytes(), before)

    def test_catalog_and_select_previous_species(self):
        self.install(self.pack(), 7)
        second = dict(self.spec, id="pink_jelly", shape="jelly", school=False)
        self.install(self.pack("1.1.0", spec=second), 8)
        data = bytearray()
        while True:
            response = self.ota.handle("PHONE", CATALOG_FRAME.pack(1, CATALOG, 99, len(data)))
            v, op, sid, size, offset = CATALOG_HEADER.unpack_from(response)
            self.assertEqual((v, op, sid, offset), (1, CATALOG_REPLY, 99, len(data)))
            data.extend(response[CATALOG_HEADER.size:])
            if len(data) >= size:
                break
        summary = json.loads(data)
        self.assertEqual({item["id"] for item in summary["species"]}, {"rainbow_fish", "pink_jelly"})
        select = SELECT_CATALOG_FRAME.pack(1, SELECT_CATALOG, 100, species_key("rainbow_fish"), 65535, 65535, 65535)
        self.assertEqual(self.send(select)[3], OK)
        self.assertIsNone(self.ota.registry.read()["species"]["rainbow_fish"]["active"])

    def test_phase04_shapes_and_reserved_species(self):
        from services.neonpack import BUILTINS, SHAPES, validate_spec
        bundled = json.loads(Path("godot/data/species.json").read_text())
        self.assertEqual(len(bundled), 120)
        self.assertEqual(BUILTINS, {s["id"] for s in bundled})
        self.assertEqual(SHAPES, {s["shape"] for s in bundled})
        with self.assertRaises(PackError):
            validate_spec(dict(self.spec, id="octopus"), "octopus")
        octo = dict(self.spec, id="purple_octopus", shape="octopus", school=False)
        record = verify_pack(self.pack("1.0.0", spec=octo), self.pub)
        self.assertEqual(record["spec"]["shape"], "octopus")
        with zipfile.ZipFile(self.root / "1.0.0.neonpack") as z:
            self.assertEqual(json.loads(z.read("manifest.json"))["minEngineVersion"], "1.1.0")

    def test_named_appearance_package(self):
        spec=dict(self.spec, displayName="小彩虹", appearance={"pattern":"spots","accent":"#AA55FF","finColor":"#55FFAA"})
        record=verify_pack(self.pack(spec=spec),self.pub)
        self.assertEqual(record["spec"]["displayName"],"小彩虹")
        self.assertEqual(record["spec"]["appearance"]["pattern"],"spots")
        from services.neonpack import validate_spec
        for bad in (dict(spec,displayName="bad\nname"),dict(spec,appearance={"pattern":"script","accent":"#AA55FF","finColor":"#55FFAA"})):
            with self.assertRaises(ValueError):
                validate_spec(bad,bad["id"])

    def test_verified_archive_digest_and_owner_isolation(self):
        path=self.pack()
        self.transfer(path)
        self.cmd(VERIFY)
        self.wait_phase(VERIFIED)
        self.assertEqual(self.ota.state["verifiedDigest"],hashlib.sha256(path.read_bytes()).hexdigest())
        for op in (QUERY,INSTALL,CANCEL):
            for feeding in (False,True):
                reply=self.cmd(op,owner="OTHER",feeding=feeding)
                self.assertEqual(reply[3:],(STATE,0,0,0))
        # A second valid signed archive may not replace the verified bytes.
        newer=self.pack(spec=dict(self.spec,color="#112233"))
        self.ota.part.write_bytes(newer.read_bytes())
        self.ota.state["size"]=newer.stat().st_size
        self.cmd(INSTALL)
        deadline=time.monotonic()+8
        while self.cmd(QUERY)[4]!=FAILED and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertEqual(self.cmd(QUERY)[4],FAILED)
        self.assertFalse(self.ota.registry.path.exists())

    def test_catalog_engine_and_shadowed_resource(self):
        registry=self.ota.registry
        record=verify_pack(self.pack(),self.pub)
        record["speciesId"]="blue_whale"
        record["spec"]["id"]="blue_whale"
        from services.neonpack import atomic_json
        atomic_json(registry.path,{"schemaVersion":1,"revision":1,"species":{"blue_whale":{"active":"1.0.0","versions":{"1.0.0":record}}}})
        raw=self.ota.handle("PHONE",CATALOG_FRAME.pack(1,CATALOG,99,0))
        total=CATALOG_HEADER.unpack_from(raw)[3]
        data=bytearray(raw[10:])
        while len(data)<total:
            data.extend(self.ota.handle("PHONE",CATALOG_FRAME.pack(1,CATALOG,99,len(data)))[10:])
        summary=json.loads(data)
        self.assertEqual(summary["engineVersion"],"2.0.0")
        self.assertEqual(summary["capabilities"]["packSchemas"],[1,2])
        self.assertIn("authoredLifecycle",summary["capabilities"]["features"])
        self.assertIn("regionalFoodWeb",summary["capabilities"]["features"])
        self.assertIn("regionalHabitat",summary["capabilities"]["features"])
        self.assertTrue(summary["species"][0]["shadowed"])
        self.assertEqual(self.send(CATALOG_FRAME.pack(1,CATALOG,99,total))[3],STATE)
        with self.assertRaises(PackError): registry.select("blue_whale","1.0.0")
        registry.select("blue_whale",None)
        self.assertIsNone(registry.read()["species"]["blue_whale"]["active"])

    def test_signed_regional_habitat(self):
        habitat={"biomes":["pacific_reef"],"temperatureC":[20,30],"salinityPSU":[30,40],"depthMeters":[0,100]}
        path=self.pack(spec=dict(self.spec,habitat=habitat))
        record=verify_pack(path,self.pub)
        self.assertEqual(record["spec"]["habitat"],habitat)
        with zipfile.ZipFile(path) as z:
            self.assertEqual(json.loads(z.read("manifest.json"))["minEngineVersion"],"1.4.0")
        for bad in (dict(habitat,biomes=["unknown"]),dict(habitat,temperatureC=[30,20]),dict(habitat,salinityPSU=[False,40]),dict(habitat,depthMeters=[0,11001])):
            with self.assertRaises(PackError): self.pack(spec=dict(self.spec,habitat=bad))

    def test_signed_habitat_narrow_bounds_preserved_through_install(self):
        # Sign, verify and install the real archive; the runtime must not
        # widen the authored envelope when fantasy policy is selected.
        habitat={"biomes":["pacific_reef"],"temperatureC":[26.9995,27.0005],"salinityPSU":[34.9995,35.0005],"depthMeters":[0,100]}
        path=self.pack(spec=dict(self.spec,habitat=habitat))
        record=verify_pack(path,self.pub)
        self.assertEqual(record["spec"]["habitat"],habitat)
        self.install(path)
        registry=self.ota.registry
        active=registry.read()["species"][self.spec["id"]]
        version=active["active"]
        self.assertEqual(active["versions"][version]["spec"]["habitat"],habitat)

    def test_signed_regional_trophic(self):
        habitat={"biomes":["pacific_reef"],"temperatureC":[20,30],"salinityPSU":[30,40],"depthMeters":[0,100]}
        trophic={"role":"consumer","stocks":["zoo"],"prey":["shrimp"]}
        spec=dict(self.spec,habitat=habitat,trophic=trophic)
        path=self.pack(spec=spec)
        self.assertEqual(verify_pack(path,self.pub)["spec"]["trophic"],trophic)
        with zipfile.ZipFile(path) as z:
            self.assertEqual(json.loads(z.read("manifest.json"))["minEngineVersion"],"1.5.0")
        for bad in (dict(trophic,stocks=["unknown"]),dict(trophic,stocks=[]),dict(trophic,prey=[spec["id"]]),dict(trophic,prey=["custom_missing"]),dict(trophic,role="producer"),dict(trophic,role="scavenger")):
            with self.assertRaises(PackError): self.pack(spec=dict(spec,trophic=bad))
        with self.assertRaises(PackError): self.pack(spec=dict(self.spec,trophic=trophic))

    def test_cancel_and_limits(self):
        self.assertEqual(self.begin(0)[3], INVALID)
        self.assertEqual(self.begin(300000)[3], INVALID)
        self.assertEqual(self.begin(20)[3], OK)
        self.assertEqual(self.begin(20, 8)[3], BUSY)
        self.assertEqual(self.cmd(INSTALL)[3], STATE)
        self.assertEqual(self.data(0, b"X" * 21)[3], INVALID)
        self.assertEqual(self.cmd(CANCEL)[4], CANCELLED)
        self.assertEqual(self.cmd(QUERY)[5], 0)
        self.assertEqual(self.begin(5, 8)[3], OK)


if __name__ == "__main__":
    unittest.main()

