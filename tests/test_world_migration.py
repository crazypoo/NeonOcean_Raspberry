import tempfile
import unittest
import uuid
import sqlite3
from contextlib import closing
from pathlib import Path
from copy import deepcopy
from services.world_migration import move, transform, ROUTES, migration_candidates, seasonal_pass_locked, seasonal_preview
from services.worlds import Worlds
from services.world_store import WorldStore
from services.neonpack import atomic_json
from test_world_store import sample, UID

def cfg(ocean,biome):
    return dict(catalogVersion=1,oceanId=ocean,biomeId=biome,mode="natural",timeScale=1,acceptProvisional=True)

def fixture(ocean,biome,populated):
    d=sample()
    d["bootstrap"]={"config":cfg(ocean,biome)}
    d["lifeProfileVersion"]=4
    d["life"].update(mode="natural",clock=100)
    d["world"].update(next_id=2,elapsed=120,population_revision=0)
    d["ecology"].update(temperature=10 if ocean=="atlantic" else 3,environment_enabled=True,clock=100,hunt_targets={},pack_targets={},guard_targets={},hunt_cooldown={})
    d["territory"].update(contests={},cooldowns={},retreats={})
    d["regionalEnvironment"]={"migrationWindow":True}
    m=dict(digestOpening=2 if populated else 0,gutOpening=3 if populated else 0,digestIn=0,digestOut=0,gutIn=0,gutOut=0,externalInput=0,externalOutput=0)
    d["balance"]={"materialLedger":m}
    if populated:
        c=d["world"]["creatures"][0]
        d["life"]["lineage"][UID]["species_id"]="humpback_whale"
        c.update(spec={"id":"humpback_whale","min_y":80,"max_y":400},id=1,energy=80,satiety=80,digest_mass=2,gut_waste=3,genome={"size":1},age_seconds=315576000)
    else:
        d["world"]["creatures"]=[]
        d["life"]["lineage"]={}
    return d

class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.target=str(uuid.uuid4())
        self.request=str(uuid.uuid4())
        self.w=Worlds(self.root)
        state=self.w.read()
        state["worlds"][self.target]={"id":self.target,"config":cfg("southern","southern_open")}
        atomic_json(self.w.path,state)
        for key,data in (("legacy",fixture("atlantic","atlantic_shelf",True)),(self.target,fixture("southern","southern_open",False))):
            store=WorldStore(self.w.world_root(key))
            try: store.save(data)
            finally: store.close()
    def transfer(self):
        return move(self.root,"legacy",self.target,UID,self.request)
    def test_atomic_and_idempotent(self):
        self.assertEqual(self.transfer()["state"],"completed")
        a,b=[self.w.snapshot(k)["data"] for k in ("legacy",self.target)]
        self.assertEqual(a["world"]["creatures"],[])
        c=b["world"]["creatures"][0]
        self.assertEqual(c["uuid"],UID)
        self.assertEqual(c["age_seconds"],315576000)
        self.assertEqual(c["digest_mass"],2)
        self.assertEqual(c["gut_waste"],3)
        self.assertEqual(a["balance"]["materialLedger"]["externalOutput"],5)
        self.assertEqual(b["balance"]["materialLedger"]["externalInput"],5)
        self.assertEqual(a["life"]["lineage"][UID]["migration_to"],self.target)
        self.assertEqual(self.transfer()["state"],"completed")
        self.assertEqual(len(self.w.snapshot(self.target)["data"]["world"]["creatures"]),1)
        store=WorldStore(self.root)
        try:
            with store.db: store.db.execute("UPDATE snapshots SET digest='bad' WHERE id=(SELECT MAX(id) FROM snapshots)")
            with self.assertRaises(ValueError): store.load()
            with self.assertRaises(ValueError): store.reset()
        finally: store.close()
    def test_cognition_local_memory_migration_and_return(self):
        import struct
        from services.cognition_contract import validate
        f64=lambda x: struct.pack("<d",x).hex()
        for version in (1,2):
            with self.subTest(version=version):
                a=fixture("atlantic","atlantic_shelf",True)
                b=fixture("southern","southern_open",False)
                c=a["world"]["creatures"][0]
                c["spec"]["id"]="orca"
                c["orca_population_model"]="north_pacific_resident"
                a["life"]["lineage"][UID]["species_id"]="orca"
                other=str(uuid.uuid4())
                survivor=deepcopy(c)
                survivor["uuid"]=other
                survivor["id"]=2
                a["world"]["creatures"].append(survivor)
                a["world"]["next_id"]=3
                record={"kind":"food","region":4,"at":f64(100.25) if version==2 else 100.25,
                        "tick":"0" if version==2 else 0,"count":1,
                        "strength":f64(0.12345678901234567) if version==2 else 0.12345678901234567}
                a["cognition"]={"version":version,"rows":{UID:{"food:4":deepcopy(record)},other:{"food:4":deepcopy(record)}}}
                b["cognition"]={"version":version,"rows":{}}
                if version==2:
                    for d in (a,b):
                        d["cognition"]["clock"]=f64(120.0)
                before=deepcopy((a,b))
                x,y=transform(a,b,UID,"legacy",self.target)
                self.assertEqual((a,b),before)
                self.assertEqual(x["cognition"]["rows"],{other:{"food:4":record}})
                self.assertEqual(y["cognition"],b["cognition"])
                self.assertEqual(y["world"]["creatures"][0]["orca_population_model"],"north_pacific_resident")
                for d in (x,y):
                    validate(d["cognition"],d["world"],d["ecology"])
                y["cognition"]["rows"][UID]={"food:4":deepcopy(record)}
                y2,x2=transform(y,x,UID,self.target,"legacy")
                self.assertEqual(y2["cognition"]["rows"],{})
                self.assertEqual(x2["cognition"]["rows"],{other:{"food:4":record}})
                for d in (y2,x2):
                    validate(d["cognition"],d["world"],d["ecology"])

    def test_cognition_migration_real_store_and_rollback(self):
        import struct
        store=WorldStore(self.w.world_root("legacy"))
        try:
            a=store.load()["data"]
            a["cognition"]={"version":2,"clock":struct.pack("<d",120.0).hex(),"rows":{
                UID:{"food:4":{"kind":"food","region":4,"at":struct.pack("<d",100.25).hex(),
                    "tick":"0","count":1,"strength":struct.pack("<d",0.5).hex()}}}}
            store.save(a)
        finally:
            store.close()
        before=[self.w.snapshot(k)["data"] for k in ("legacy",self.target)]
        with closing(sqlite3.connect(self.w.world_root(self.target)/"world.sqlite3")) as db, db:
            db.execute("CREATE TRIGGER fail_cognition_insert BEFORE INSERT ON snapshots BEGIN SELECT RAISE(ABORT,'injected'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError,"injected"):
            self.transfer()
        self.assertEqual([self.w.snapshot(k)["data"] for k in ("legacy",self.target)],before)
        with closing(sqlite3.connect(self.w.world_root(self.target)/"world.sqlite3")) as db, db:
            db.execute("DROP TRIGGER fail_cognition_insert")
        self.assertEqual(self.transfer()["state"],"completed")
        source,target=[self.w.snapshot(k)["data"] for k in ("legacy",self.target)]
        self.assertEqual(source["cognition"]["rows"],{})
        self.assertEqual(target.get("cognition"),before[1].get("cognition"))
        self.assertEqual(target["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(self.transfer()["state"],"completed")

    def test_structural_mass_transfer_and_reject_stale_index(self):
        a=fixture("atlantic","atlantic_shelf",True)
        b=fixture("southern","southern_open",False)
        a["world"]["creatures"][0]["structural_mass"]=12.5
        for data,masses,total in ((a,{UID:12.5},12.5),(b,{},0)):
            data["balance"].update(bodyShadowMasses=masses,bodyShadowCurrent=total,
                bodyShadow={"opening":total,"immigration":0,"emigration":0})
        for defect in ("value","identity","total","missing_actual","partial"):
            bad=deepcopy(a)
            if defect=="value": bad["balance"]["bodyShadowMasses"][UID]=11
            elif defect=="identity": bad["balance"]["bodyShadowMasses"]["unexpected"]=0
            elif defect=="total": bad["balance"]["bodyShadowCurrent"]=11
            elif defect=="missing_actual": del bad["world"]["creatures"][0]["structural_mass"]
            else: del bad["balance"]["bodyShadowMasses"]
            before=deepcopy(bad)
            with self.assertRaises(ValueError):
                transform(bad,b,UID,"legacy",self.target)
            self.assertEqual(bad,before)
        x,y=transform(a,b,UID,"legacy",self.target)
        self.assertEqual(x["balance"]["bodyShadowMasses"],{})
        self.assertEqual(y["balance"]["bodyShadowMasses"],{UID:12.5})
        self.assertEqual(x["balance"]["bodyShadowCurrent"],0)
        self.assertEqual(y["balance"]["bodyShadowCurrent"],12.5)
        self.assertEqual(x["balance"]["bodyShadow"]["emigration"],12.5)
        self.assertEqual(y["balance"]["bodyShadow"]["immigration"],12.5)
        self.assertEqual(y["world"]["creatures"][0]["structural_mass"],12.5)
        x2,y2=transform(y,x,UID,self.target,"legacy")
        self.assertEqual(x2["balance"]["bodyShadow"]["emigration"],12.5)
        self.assertEqual(y2["balance"]["bodyShadow"]["immigration"],12.5)
        self.assertEqual(y2["balance"]["bodyShadowMasses"],{UID:12.5})
        self.assertEqual(a["balance"]["bodyShadowMasses"],{UID:12.5})
        self.assertEqual(b["balance"]["bodyShadowMasses"],{})

    def test_round_trip_preserves_identity(self):
        self.transfer()
        request=str(uuid.uuid4())
        self.assertEqual(move(self.root,self.target,"legacy",UID,request)["state"],"completed")
        a,b=[self.w.snapshot(k)["data"] for k in ("legacy",self.target)]
        self.assertEqual(len(a["world"]["creatures"]),1)
        self.assertEqual(a["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(a["world"]["creatures"][0]["age_seconds"],315576000)
        self.assertEqual(a["world"]["creatures"][0]["digest_mass"],2)
        self.assertIsNone(a["life"]["lineage"][UID]["removed_at"])
        self.assertEqual(b["world"]["creatures"],[])
        self.assertEqual(b["life"]["lineage"][UID]["migration_to"],"legacy")
        self.assertEqual(move(self.root,self.target,"legacy",UID,request)["state"],"completed")
        self.assertEqual(len(self.w.snapshot("legacy")["data"]["world"]["creatures"]),1)
        self.assertEqual(a["balance"]["materialLedger"]["externalInput"],5)
        self.assertEqual(b["balance"]["materialLedger"]["externalOutput"],5)
    def test_coordinated_backup_recovery_after_migration(self):
        from services.world_backup import export,recover
        self.transfer()
        with tempfile.TemporaryDirectory() as tmp:
            backup=Path(tmp)/"backup"
            restored=Path(tmp)/"restored"
            self.assertEqual(export(self.root,backup)["worlds"],2)
            self.assertEqual(recover(backup,restored)["worlds"],2)
            w=Worlds(restored)
            self.assertEqual(w.snapshot("legacy")["data"]["world"]["creatures"],[])
            self.assertEqual(w.snapshot(self.target)["data"]["world"]["creatures"][0]["uuid"],UID)
            # Old receipts remain idempotent after restoring the whole set.
            self.assertEqual(move(restored,"legacy",self.target,UID,self.request)["state"],"completed")
            with self.assertRaises(ValueError): recover(backup,restored)
            db=backup/"instances"/self.target/"world"/"world.sqlite3"
            db.write_bytes(b"corrupt")
            bad=Path(tmp)/"bad"
            with self.assertRaises(ValueError): recover(backup,bad)
            self.assertFalse(bad.exists())
    def test_archive_backup_preserves_metadata_without_restoring_trust(self):
        from services.world_backup import export,recover
        import uuid
        archive={"op":"world_archive","worldId":self.target,"revision":self.w.read()["revision"],"requestId":str(uuid.uuid4())}
        listing=self.w.command(archive)
        self.assertEqual(listing["archivedWorlds"][0]["id"],self.target)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            settings=root/"settings";settings.mkdir()
            ota=root/"ota";ota.mkdir()
            atomic_json(settings/"mode.json",{"mode":2,"revision":3})
            atomic_json(ota/"registry.json",{"schemaVersion":1,"revision":0,"species":{}})
            backup=root/"backup";restored=root/"restored"
            export(self.root,backup,legacy_ecology_root=settings,ota_root=ota)
            recover(backup,restored)
            w=Worlds(restored)
            self.assertIn(self.target,w.read()["archived"])
            self.assertEqual(w.read()["revision"],listing["revision"]+1)
            self.assertEqual(w.snapshot(self.target)["data"],self.w.snapshot(self.target)["data"])
            self.assertTrue((restored/"legacy-settings/ecology/mode.json").is_file())
            self.assertTrue((restored/"resource-references.json").is_file())
            self.assertFalse((restored/"ota/registry.json").exists())

    def test_backup_rejects_omitted_settled_database(self):
        from services.world_backup import export,recover,INDEX
        from services.neonpack import strict_json
        with tempfile.TemporaryDirectory() as tmp:
            backup=Path(tmp)/"backup"
            export(self.root,backup)
            index=strict_json((backup/INDEX).read_bytes())
            name=f"instances/{self.target}/world/world.sqlite3"
            del index["files"][name]
            atomic_json(backup/INDEX,index)
            with self.assertRaises(ValueError): recover(backup,Path(tmp)/"omitted")
            (backup/name).unlink()
            with self.assertRaises(ValueError): recover(backup,Path(tmp)/"missing")
            self.assertFalse((Path(tmp)/"missing").exists())
    def test_return_rejects_unrelated_tombstone(self):
        self.transfer()
        a,b=[self.w.snapshot(k)["data"] for k in ("legacy",self.target)]
        for field,value in (("migration_to","other"),("death_at",1),("children",["other"]),("species_id","orca")):
            bad=deepcopy(a)
            bad["life"]["lineage"][UID][field]=value
            with self.assertRaises(ValueError):
                transform(b,bad,UID,self.target,"legacy")
    def test_rollback_if_target_write_fails(self):
        with sqlite3.connect(self.w.world_root(self.target)/"world.sqlite3") as db:
            db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON snapshots BEGIN SELECT RAISE(ABORT,'injected'); END")
        with self.assertRaises(sqlite3.Error): self.transfer()
        self.assertEqual(len(self.w.snapshot("legacy")["data"]["world"]["creatures"]),1)
        self.assertEqual(self.w.snapshot(self.target)["data"]["world"]["creatures"],[])
    def test_route_preview_and_explicit_boundary(self):
        a,b=[self.w.snapshot(k)["data"] for k in ("legacy",self.target)]
        before=deepcopy((a,b))
        self.assertEqual(migration_candidates(a,b,"legacy",self.target),[UID])
        self.assertEqual((a,b),before)
        for index in (0,1):
            for boundary in ("closed","semi_open"):
                worlds=deepcopy([a,b])
                worlds[index]["balance"]["boundaryMode"]=boundary
                self.assertEqual(migration_candidates(*worlds,"legacy",self.target),[])
                with self.assertRaises(ValueError):
                    transform(*worlds,UID,"legacy",self.target)

    def test_automatic_candidate_transaction(self):
        result=move(self.root,"legacy",self.target,None,self.request)
        self.assertEqual(result,{"requestId":self.request,"state":"completed","uuid":UID})
        self.assertEqual(move(self.root,"legacy",self.target,None,self.request),result)
        self.assertEqual(len(self.w.snapshot(self.target)["data"]["world"]["creatures"]),1)
        with self.assertRaises(ValueError):
            move(self.root,"legacy",self.target,UID,self.request)
        empty=move(self.root,"legacy",self.target,None,str(uuid.uuid4()))
        self.assertEqual(empty["state"],"no_candidate")
        self.assertIsNone(empty["uuid"])
        self.assertEqual(len(self.w.snapshot(self.target)["data"]["world"]["creatures"]),1)

    def test_quiescent_seasonal_pass(self):
        import fcntl
        for key in ("legacy",self.target):
            store=WorldStore(self.w.world_root(key))
            try:
                data=store.load()["data"]
                data["balance"]["boundaryMode"]="open"
                data["regionalEnvironment"]["migrationWindows"]=1
                store.save(data)
            finally: store.close()
        with (self.root/"supervisor.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertEqual(seasonal_preview(self.w),("legacy",1))
            result=seasonal_pass_locked(self.w)
            self.assertEqual(result["state"],"completed")
            self.assertIsNone(seasonal_preview(self.w))
            self.assertEqual(result["uuid"],UID)
            self.assertEqual(seasonal_pass_locked(self.w)["state"],"no_candidate")
        self.assertEqual(len(self.w.snapshot(self.target)["data"]["world"]["creatures"]),1)

    def test_seasonal_arrival_requires_next_window(self):
        from services.world_migration import seasonal_residence_ready
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT)")
            self.assertTrue(seasonal_residence_ready(db,UID,1))
            db.execute("INSERT INTO metadata VALUES(?,?)",("seasonal_arrival:"+UID,"4"))
            self.assertFalse(seasonal_residence_ready(db,UID,4))
            self.assertTrue(seasonal_residence_ready(db,UID,5))

    def test_reject_unsafe(self):
        a,b=[self.w.snapshot(k)["data"] for k in ("legacy",self.target)]
        for key,value in (("protected",True),("brooding",True),("parents",["other"]),("health",30)):
            bad=deepcopy(a)
            bad["world"]["creatures"][0][key]=value
            with self.assertRaises(ValueError): transform(bad,b,UID,"legacy",self.target)
        a["regionalEnvironment"]["migrationWindow"]=False
        with self.assertRaises(ValueError): transform(a,b,UID,"legacy",self.target)
