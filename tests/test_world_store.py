import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from services.world_store import WorldStore, SCHEMA
from services.device import Device
from services.scenes import BEGIN, DATA, HEADER, ACK, OK

UID="12345678-1234-4234-8234-123456789abc"
def sample(health=90):
    return {"schemaVersion":1,"world":{"creatures":[{"uuid":UID,"spec":{"id":"neon_fish"},"sex":"male","age_seconds":30,"stage":"adult","health":health,"generation":0,"protected":False}],"foods":[]},"life":{"lineage":{UID:{"uuid":UID,"children":[],"parents":[]}},"events":[],"pairs":[],"broods":[],"births":0,"deaths":0,"mutations":0,"mode":"pet","time_scale":1},"ecology":{"detritus":[],"oxygen":90,"quality":95,"nutrients":12},"territory":{"sites":[]},"social":{"relations":{}},"scene":{"active":"mixed_ocean"}}

class WorldTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.store=WorldStore(self.root)
        self.addCleanup(self.store.close)
    def test_observe_growth_persists_beyond_snapshot_retention_and_fences_restore(self):
        from services.observe_growth import read
        data=sample()
        data["life"]["clock"]=0
        first=self.store.save(data,now=1000)
        backup=self.root/"growth-backup.sqlite3"
        self.store.backup(backup)
        for index in range(1,6):
            data["life"]["clock"]=index*3600
            data["world"]["creatures"][0]["age_seconds"]=30+index*3600
            self.store.save(data,now=1000+index)
        pinned=self.store.load()
        points=read(self.store,pinned,UID)["samples"]
        self.assertEqual(len(points),6)
        self.assertEqual(points[0]["snapshotId"],first)
        self.assertEqual(points[-1]["ageSeconds"],18030)
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0],3)
        self.store.save(data,now=1007)
        self.assertEqual(len(read(self.store,self.store.load(),UID)["samples"]),6)
        self.store.restore(backup)
        restored=read(self.store,self.store.load(),UID)["samples"]
        self.assertEqual(len(restored),1)
        self.assertEqual(restored[0]["ageSeconds"],30)
        self.store.reset()
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM observe_growth_samples").fetchone()[0],0)

    def test_adaptation_wire_validation_and_atomic_rejection(self):
        import copy, struct
        from services.adaptation_contract import SCORES, detach_migrant
        data=sample()
        data["adaptation"]={"version":1,"rows":{UID:{key:struct.pack("<d",0.12345678901234567).hex() for key in SCORES}}}
        head=self.store.save(data)
        self.assertEqual(self.store.load()["data"]["adaptation"],data["adaptation"])
        for edit in ("orphan","bad_score","missing","unsupported","nonpilot"):
            bad=copy.deepcopy(data)
            if edit=="orphan": bad["adaptation"]["rows"]["other"]=bad["adaptation"]["rows"].pop(UID)
            elif edit=="bad_score": bad["adaptation"]["rows"][UID]["pressureLoad"]="ffffffffffffffff"
            elif edit=="missing": del bad["adaptation"]["rows"][UID]["pressureLoad"]
            elif edit=="unsupported": bad["adaptation"]["version"]=3
            else: bad["world"]["creatures"][0]["spec"]["id"]="orca"
            with self.subTest(edit=edit):
                with self.assertRaises(ValueError): self.store.save(bad)
                self.assertEqual(self.store.load()["headSnapshotId"],head)
        version2=copy.deepcopy(data)
        version2["adaptation"]["version"]=2
        version2["adaptation"]["rows"][UID]["saltDirection"]=struct.pack("<d",-1.0).hex()
        head=self.store.save(version2)
        self.assertEqual(self.store.load()["data"]["adaptation"],version2["adaptation"])
        for direction in (0.0,0.5,2.0):
            bad=copy.deepcopy(version2)
            bad["adaptation"]["rows"][UID]["saltDirection"]=struct.pack("<d",direction).hex()
            with self.assertRaisesRegex(ValueError,"adaptation salt direction"): self.store.save(bad)
            self.assertEqual(self.store.load()["headSnapshotId"],head)
        source=copy.deepcopy(version2)
        destination=sample()
        detach_migrant(source,destination,UID)
        self.assertEqual(source["adaptation"]["rows"],{})
        self.assertNotIn("adaptation",destination)
        self.store.save(sample())
        self.assertNotIn("adaptation",self.store.load()["data"])

    def test_exact_genome_sqlite_backup_and_atomic_rejection(self):
        import copy, struct
        from services.evolution_contract import exact_genome
        def wire(genome):
            return {key:struct.pack("<d",value).hex() for key,value in genome.items() if key!="mutated"}
        def set_genome(row,key,genome):
            row[key]=copy.deepcopy(genome)
            row[key+"F64"]=wire(genome)
        data=sample()
        parent={"hue":0.0,"size":1.1234567890123457,"speed":0.9876543210987654,"boldness":0.4,"mutated":False}
        resident=data["world"]["creatures"][0]
        row=data["life"]["lineage"][UID]
        row.update(species_id="neon_fish",generation=0)
        set_genome(resident,"genome",parent)
        set_genome(row,"genome",parent)
        # Simulate the renderer decimal projection rounding while retaining
        # its exact transport. The SQLite layer must not normalize either.
        resident["genome"]["speed"]=0.987654321098765
        brood={"count":1,"parents":[UID],"spec":{"id":"neon_fish"},"generation":1,"geneticsVersion":1}
        set_genome(brood,"genome_a",parent)
        set_genome(brood,"genome_b",parent)
        data["life"]["broods"].append(brood)
        head=self.store.save(data)
        saved=self.store.load()["data"]
        self.assertEqual(saved["world"]["creatures"][0],resident)
        self.assertEqual(saved["life"]["lineage"][UID],row)
        self.assertEqual(saved["life"]["broods"],[brood])
        self.assertEqual(exact_genome(saved["world"]["creatures"][0],"genome"),parent)
        for edit in ("missing","nonfinite","mismatch","out_of_bounds","lineage","brood","parent","generation","version","resident_lineage_conflict","resident_species_conflict"):
            bad=copy.deepcopy(data)
            c=bad["world"]["creatures"][0]
            p=bad["life"]["lineage"][UID]
            b=bad["life"]["broods"][0]
            if edit=="missing": del c["genomeF64"]["speed"]
            elif edit=="nonfinite": c["genomeF64"]["speed"]="ffffffffffffffff"
            elif edit=="mismatch": c["genome"]["speed"]=1.2
            elif edit=="out_of_bounds": c["genomeF64"]["speed"]=struct.pack("<d",1.5).hex()
            elif edit=="lineage": p["genomeF64"]["size"]="bad"
            elif edit=="brood": b["genome_bF64"]["size"]="bad"
            elif edit=="parent":
                b["genome_a"]["speed"]=1.2
                b["genome_aF64"]["speed"]=struct.pack("<d",1.2).hex()
            elif edit=="generation": b["generation"]=2
            elif edit=="resident_lineage_conflict":
                c["genome"]["speed"]=1.2
                c["genomeF64"]["speed"]=struct.pack("<d",1.2).hex()
            elif edit=="resident_species_conflict": c["spec"]["id"]="clownfish"
            else: b["geneticsVersion"]=True
            with self.subTest(edit=edit):
                with self.assertRaises(ValueError): self.store.save(bad)
                self.assertEqual(self.store.load()["headSnapshotId"],head)
        backup=self.root/"genetic-backup.sqlite3"
        self.store.backup(backup)
        self.store.save(sample())
        self.store.restore(backup)
        restored=self.store.load()["data"]
        self.assertEqual(restored["world"]["creatures"][0],resident)
        self.assertEqual(restored["life"]["lineage"][UID],row)
        self.assertEqual(restored["life"]["broods"],[brood])
        legacy=copy.deepcopy(data)
        for r in [legacy["world"]["creatures"][0],legacy["life"]["lineage"][UID],legacy["life"]["broods"][0]]:
            for k in list(r):
                if k.endswith("F64"): del r[k]
        del legacy["life"]["broods"][0]["geneticsVersion"]
        self.store.save(legacy)
        self.assertEqual(self.store.load()["data"]["life"]["broods"],legacy["life"]["broods"])

    def test_cognition_wire_validation_and_atomic_rejection(self):
        import copy, struct
        def f64(value): return struct.pack("<d",value).hex()
        data=sample()
        data["cognition"]={"version":2,"clock":f64(0.0),"rows":{UID:{"visit:4":{"kind":"visit","region":4,"at":f64(0.0),"tick":"0","count":1,"strength":f64(0.15)}}}}
        head=self.store.save(data)
        self.assertEqual(self.store.load()["data"]["cognition"],data["cognition"])
        for field,value in (("at","ffffffffffffffff"),("at",f64(1.0)),("tick","00"),("tick","1"),("strength",f64(1.1)),("count",2.5)):
            bad=copy.deepcopy(data)
            bad["cognition"]["rows"][UID]["visit:4"][field]=value
            with self.subTest(field=field,value=value):
                with self.assertRaises(ValueError): self.store.save(bad)
                self.assertEqual(self.store.load()["headSnapshotId"],head)
        bad=copy.deepcopy(data)
        bad["cognition"]["version"]=3
        with self.assertRaises(ValueError): self.store.save(bad)
        bad=copy.deepcopy(data)
        bad["cognition"]["rows"]["other-world-resident"]={}
        with self.assertRaises(ValueError): self.store.save(bad)
        old=sample()
        old["cognition"]={"version":1,"rows":{UID:{"visit:4":{"kind":"visit","region":4,"at":0.0,"tick":0,"count":1,"strength":0.15}}}}
        self.store.save(old)
        self.assertEqual(self.store.load()["data"]["cognition"],old["cognition"])

    def test_orca_technique_exact_wire_and_wrong_owner(self):
        import copy, struct
        data=sample()
        data["world"]["creatures"][0]["spec"]["id"]="orca"
        f64=lambda x: struct.pack("<d",x).hex()
        row={"kind":"orca_mammal_intercept","region":4,"at":f64(0.0),"tick":"0","count":3,"strength":f64(0.43210987654321)}
        data["cognition"]={"version":2,"clock":f64(0.0),"rows":{UID:{"orca_mammal_intercept:4":row}}}
        head=self.store.save(data)
        self.assertEqual(self.store.load()["data"]["cognition"],data["cognition"])
        bad=copy.deepcopy(data)
        bad["world"]["creatures"][0]["spec"]["id"]="dolphin"
        with self.assertRaisesRegex(ValueError,"cognition technique owner"):
            self.store.save(bad,expected_head=head)
        bad=copy.deepcopy(data)
        bad["cognition"]["rows"][UID]["orca_unknown_intercept:4"]=bad["cognition"]["rows"][UID].pop("orca_mammal_intercept:4")
        bad["cognition"]["rows"][UID]["orca_unknown_intercept:4"]["kind"]="orca_unknown_intercept"
        with self.assertRaisesRegex(ValueError,"cognition record identity"):
            self.store.save(bad,expected_head=head)
        self.assertEqual(self.store.load()["snapshotId"],head)
        self.assertEqual(self.store.load()["data"]["cognition"],data["cognition"])

    def test_durable_orca_population_label(self):
        import copy
        data=sample()
        data["world"]["creatures"][0]["spec"]["id"]="orca"
        data["world"]["creatures"][0]["orca_population_model"]="north_pacific_resident"
        head=self.store.save(data)
        self.assertEqual(self.store.load()["data"]["world"]["creatures"][0]["orca_population_model"],"north_pacific_resident")
        for value in ("unknown",None,12,[]):
            bad=copy.deepcopy(data)
            bad["world"]["creatures"][0]["orca_population_model"]=value
            with self.assertRaisesRegex(ValueError,"invalid resident orca population model"):
                self.store.save(bad,expected_head=head)
        bad=copy.deepcopy(data)
        bad["world"]["creatures"][0]["spec"]["id"]="dolphin"
        with self.assertRaisesRegex(ValueError,"invalid resident orca population model"):
            self.store.save(bad,expected_head=head)
        self.assertEqual(self.store.load()["snapshotId"],head)
        legacy=copy.deepcopy(data)
        del legacy["world"]["creatures"][0]["orca_population_model"]
        self.store.save(legacy,expected_head=head)
        self.assertNotIn("orca_population_model",self.store.load()["data"]["world"]["creatures"][0])

    def test_cognition_paired_io_audit(self):
        import copy, struct
        from deployment.cognition_io_audit import paired_audit
        def f64(value): return struct.pack("<d",value).hex()
        a=sample()
        a["cognition"]={"version":2,"clock":f64(0.0),"rows":{UID:{"visit:4":{"kind":"visit","region":4,"at":f64(0.0),"tick":"0","count":1,"strength":f64(0.15)}}}}
        b=copy.deepcopy(a)
        b["cognition"]["rows"][UID]["visit:4"]["strength"]=f64(0.12345678901234567)
        original=copy.deepcopy([a,b])
        result=paired_audit([a,b],self.root)
        self.assertEqual([a,b],original)
        self.assertTrue(result["exactWireRestored"])
        self.assertFalse(result["physicalFlashWritesCertified"])
        self.assertEqual(result["samples"],2)
        for mode in ("baseline","advanced"):
            rows=result["rows"][mode]
            self.assertEqual(len(rows),2)
            self.assertGreater(rows[1]["snapshotId"],rows[0]["snapshotId"])
            for row in rows:
                self.assertGreater(row["walFrames"],0)
                self.assertEqual(row["walBytes"],32+row["walFrames"]*(row["pageSize"]+24))
        self.assertEqual(result["rows"]["baseline"][0]["records"],0)
        self.assertEqual(result["rows"]["advanced"][0]["records"],1)
        self.assertGreater(result["rows"]["advanced"][0]["cognitionBytes"],0)
        self.assertEqual(self.store.load(), {}) # documented empty-world contract
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 0)
        with self.assertRaises(ValueError): paired_audit([a],self.root)
        with self.assertRaises(ValueError): paired_audit([sample(),sample()],self.root)

    def test_cognition_delta_exact_reconstruction(self):
        import copy, struct
        from unittest.mock import patch
        from services import snapshot_delta
        def f64(value): return struct.pack("<d",value).hex()
        data=sample()
        data["cognition"]={"version":2,"clock":f64(0.0),"rows":{UID:{"visit:4":{"kind":"visit","region":4,"at":f64(0.0),"tick":"0","count":1,"strength":f64(0.15)}}}}
        with patch.dict("os.environ",{"NEONOCEAN_BACKGROUND_DELTA_AUDIT":"1"}):
            first=self.store.save(data)
            changed=copy.deepcopy(data)
            changed["cognition"]["rows"][UID]["visit:4"]["strength"]=f64(0.12345678901234567)
            second=self.store.save(changed)
            self.assertGreater(second,first)
            self.assertEqual(self.store.load()["data"]["cognition"],changed["cognition"])
            expected=self.store.db.execute("SELECT payload FROM snapshots WHERE id=?",(second,)).fetchone()[0]
            self.assertEqual(snapshot_delta.verify(self.store.db,second),expected)
            # Simulated damaged payload, not a physical power cut.
            with self.store.db:
                self.store.db.execute("UPDATE snapshots SET payload=? WHERE id=?",(b"damaged",second))
            self.assertEqual(snapshot_delta.reconstruct(self.store.db,second),expected)
            with self.store.db:
                self.store.db.execute("UPDATE snapshot_deltas SET payload=? WHERE target_id=?",(b"damaged",second))
            with self.assertRaises(ValueError):
                snapshot_delta.reconstruct(self.store.db,second)

    def test_renderer_candidate_promotes_only_after_verified_head(self):
        old=self.store.save(sample(80))
        head=self.store.save(sample(75))
        latest=self.store.load()
        self.assertEqual(latest["headSnapshotId"],head)
        candidate=self.store.load(before=head)
        self.assertEqual(candidate["snapshotId"],old)
        self.assertEqual(candidate["headSnapshotId"],head)
        self.assertTrue(candidate["recovered"])
        promoted=self.store.promote_renderer_candidate(head,old)
        self.assertGreater(promoted["snapshotId"],head)
        self.assertEqual(promoted["data"]["world"]["creatures"][0]["health"],80)
        self.assertTrue(promoted["recovered"])
        self.assertEqual(len(list((self.root/"backups").glob("before-renderer-recovery-*.sqlite3"))),1)
        with self.assertRaises(ValueError): self.store.load(before=promoted["snapshotId"])
        with self.assertRaises(ValueError): self.store.promote_renderer_candidate(head,old)
        next_id=self.store.save(sample(77))
        self.assertEqual(self.store.load()["snapshotId"],next_id)
        self.assertFalse(self.store.load()["recovered"])

    def test_renderer_recovery_requires_approval_for_acknowledged_changes(self):
        old=self.store.save(sample())
        data=sample()
        data["world"]["population_revision"]=1
        head=self.store.save(data)
        with self.assertRaisesRegex(ValueError,"local approval"):
            self.store.promote_renderer_candidate(head,old)
        self.assertEqual(self.store.load()["snapshotId"],head)
        from unittest.mock import patch
        trial=self.root/"release"
        trial.mkdir()
        (trial/"trial.json").write_text("{}")
        with patch.dict("os.environ",{"NEONOCEAN_RELEASE_ROOT":str(trial)}):
            with self.assertRaisesRegex(ValueError,"software trial"):
                self.store.promote_renderer_candidate(head,old,approved=True)
        self.assertEqual(self.store.load()["snapshotId"],head)
        self.assertEqual(self.store.promote_renderer_candidate(head,old,approved=True)["data"]["world"].get("population_revision",0),0)

    def test_renderer_recovery_respects_migration_floor(self):
        old=self.store.save(sample(80))
        head=self.store.save(sample(70))
        with self.store.db:
            self.store.db.execute("INSERT OR REPLACE INTO metadata VALUES('migration_floor',?)",(str(head),))
        with self.assertRaises(ValueError): self.store.load(before=head)
        with self.assertRaises(ValueError): self.store.promote_renderer_candidate(head,old,approved=True)
        self.assertEqual(self.store.load()["snapshotId"],head)

    def test_schema_transaction_retention_and_recovery(self):
        self.assertEqual(self.store.db.execute("PRAGMA user_version").fetchone()[0],SCHEMA)
        self.assertEqual(self.store.load(),{})
        for health in (80,81,82,83):
            self.store.save(sample(health))
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0],3)
        self.assertEqual(self.store.load()["data"]["world"]["creatures"][0]["health"],83)
        with self.store.db:
            self.store.db.execute("UPDATE snapshots SET digest='bad' WHERE id=(SELECT MAX(id) FROM snapshots)")
        data=self.store.load()
        self.assertTrue(data["recovered"])
        self.assertEqual(data["data"]["world"]["creatures"][0]["health"],82)
        bad=sample()
        bad["world"]["creatures"].append(bad["world"]["creatures"][0])
        with self.assertRaises(ValueError):
            self.store.save(bad)
        self.assertEqual(self.store.load()["snapshotId"],data["snapshotId"])
        with self.store.db:
            self.store.db.execute("UPDATE snapshots SET digest='bad'")
        with self.assertRaises(ValueError):
            self.store.load()
    def test_habitat_snapshot_validation_transport_and_backup(self):
        legacy=sample()
        self.store.save(legacy)
        self.assertNotIn("thermal_acclimation",Device(self.root).query({"op":"individual","uuid":UID})["record"])
        data=sample()
        data["world"]["habitat_policy"]="fantasy"
        data["world"]["creatures"][0]["thermal_acclimation"]=-0.75
        self.store.save(data)
        device=Device(self.root)
        self.assertEqual(device.query({"op":"individual","uuid":UID})["record"]["thermal_acclimation"],-0.75)
        backup=self.root/"habitat.sqlite3"
        self.store.backup(backup)
        self.store.save(legacy)
        self.store.restore(backup)
        self.assertEqual(self.store.load()["data"]["world"],data["world"])
        for invalid in (2.0,-2.0,True,"0.5",None,float("inf"),float("nan")):
            broken=sample()
            broken["world"]["creatures"][0]["thermal_acclimation"]=invalid
            with self.assertRaises(ValueError):
                self.store.save(broken)
        broken=sample()
        broken["world"]["habitat_policy"]="unsupported"
        with self.assertRaises(ValueError):
            self.store.save(broken)
        self.assertEqual(self.store.load()["data"]["world"],data["world"])

    def test_backup_restore_reset(self):
        self.store.save(sample(71))
        backup=self.root/"manual.sqlite3"
        self.store.backup(backup)
        self.store.save(sample(22))
        self.store.restore(backup)
        self.assertEqual(self.store.load()["data"]["world"]["creatures"][0]["health"],71)
        self.store.automatic_backup()
        self.store.automatic_backup()
        self.assertEqual(len(list((self.root/"backups").glob("auto-*"))),1)
        self.store.reset()
        self.assertEqual(self.store.load(),{})
        self.store.restore(backup)
        self.assertEqual(self.store.load()["data"]["world"]["creatures"][0]["uuid"],UID)
    def test_v1_migration(self):
        root=self.root/"legacy"
        root.mkdir()
        with sqlite3.connect(root/"world.sqlite3") as db:
            db.execute("CREATE TABLE snapshots(id INTEGER PRIMARY KEY AUTOINCREMENT,saved_at REAL NOT NULL,payload BLOB NOT NULL,digest TEXT NOT NULL)")
            db.execute("PRAGMA user_version=1")
        migrated=WorldStore(root)
        try:
            self.assertEqual(migrated.db.execute("PRAGMA user_version").fetchone()[0],2)
            migrated.save(sample())
            self.assertEqual(migrated.load()["data"],sample())
        finally:
            migrated.close()
    def test_device_queries_and_transport(self):
        self.store.save(sample(81))
        d=Device(self.root)
        self.assertEqual(d.command({"op":"status"})["population"],1)
        self.assertEqual(d.command({"op":"individual","uuid":UID})["record"]["health"],81)
        self.assertEqual(d.command({"op":"lineage","uuid":UID})["record"]["uuid"],UID)
        self.assertEqual(d.command({"op":"creatures","offset":0,"limit":1})["items"][0]["uuid"],UID)
        with self.assertRaises(ValueError):
            d.command({"op":"reset"})
        body=b'{"op":"status"}'
        self.assertEqual(ACK.unpack(d.handle("P",BEGIN.pack(1,32,7,len(body))))[3],OK)
        self.assertEqual(ACK.unpack(d.handle("P",DATA.pack(1,33,7,0)+body))[3],OK)
        self.assertEqual(ACK.unpack(d.handle("P",HEADER.pack(1,34,7)))[3],OK)
        self.assertEqual(json.loads(d.reply[2])["population"],1)

    def test_companion_album_living_deceased_and_migrated(self):
        data=sample()
        data["life"]["lineage"][UID].update(species_id="neon_fish",favorite=True,companion_name="Blue")
        dead="12345678-1234-4234-8234-123456789abd"
        migrated="12345678-1234-4234-8234-123456789abe"
        for uid,extra in ((dead,{"death_at":12,"age_at_death":100}), (migrated,{"removed_at":10,"migration_to":"legacy"})):
            data["life"]["lineage"][uid]={"uuid":uid,"species_id":"neon_fish","parents":[],"children":[],"favorite":True,"companion_name":"Memory",**extra}
        self.store.save(data)
        device=Device(self.root)
        page=device.query({"op":"companions","offset":0,"limit":2})
        self.assertEqual(page["total"],3)
        self.assertEqual([x["state"] for x in page["items"]],["living","deceased"])
        self.assertEqual(device.query({"op":"companions","offset":2,"limit":2})["items"][0]["state"],"migrated")
        self.assertEqual(device.query({"op":"lineage","uuid":dead})["record"]["age_at_death"],100)
    def test_visual_snapshot_list_and_detail(self):
        data=sample()
        v={"revision":2,"shape":"fish","color":"#55aaff","scale":0.48,"growth":0.6,
           "appearance":{"pattern":"spots","accent":"#112233","finColor":"#FFFFFF"}}
        data["world"]["visuals"]={UID:v}
        self.store.save(data)
        device=Device(self.root)
        self.assertEqual(device.query({"op":"creatures"})["items"][0]["visual"],v)
        self.assertEqual(device.query({"op":"individual","uuid":UID})["record"]["visual"],v)
        self.assertNotIn("visual",device.query({"op":"lineage","uuid":UID})["record"])
        self.store.save(sample())
        self.assertNotIn("visual",Device(self.root).query({"op":"creatures"})["items"][0])
    def test_archive_transaction_backup_restore(self):
        dead="12345678-1234-4234-8234-123456789abd"
        data=sample()
        data["life"]["lineage"][dead]={"uuid":dead,"children":[],"parents":[],"death_at":10}
        data["archiveCandidates"]=[dead]
        self.store.save(data)
        data["archiveCandidates"]=[]
        del data["life"]["lineage"][dead]
        self.store.save(data)
        self.assertEqual(Device(self.root).query({"op":"lineage","uuid":dead})["record"]["death_at"],10)
        backup=self.root/"archive.sqlite3"
        self.store.backup(backup)
        self.store.reset()
        self.store.restore(backup)
        self.assertEqual(Device(self.root).query({"op":"lineage","uuid":dead})["record"]["death_at"],10)
        self.assertEqual(self.store.load()["data"]["world"]["creatures"][0]["uuid"],UID)

    def test_corrupt_archive_candidate_is_not_pruned(self):
        dead="12345678-1234-4234-8234-123456789abd"
        data=sample()
        data["life"]["lineage"][dead]={"uuid":dead,"children":[],"parents":[],"death_at":10}
        data["archiveCandidates"]=[dead]
        self.store.save(data)
        with self.store.db:
            self.store.db.execute("UPDATE lineage_archive SET digest='bad'")
        recovered=self.store.load()
        self.assertIn(dead,recovered["data"]["life"]["lineage"])
        self.assertEqual(recovered["data"]["archiveCandidates"],[])
        self.store.save(data)
        self.assertEqual(self.store.load()["data"]["archiveCandidates"],[dead])
    def test_corrupt_latest_snapshot_forks_archive(self):
        dead="12345678-1234-4234-8234-123456789abd"
        base=sample()
        base["archiveCandidates"]=[]
        self.store.save(base)
        later=sample()
        later["life"]["lineage"][dead]={"uuid":dead,"children":[],"parents":[],"death_at":10}
        later["archiveCandidates"]=[dead]
        self.store.save(later)
        with self.store.db:
            self.store.db.execute("UPDATE snapshots SET digest='bad' WHERE id=(SELECT MAX(id) FROM snapshots)")
        recovered=self.store.load()
        self.assertTrue(recovered["recovered"])
        self.store.save(base)
        latest=self.store.load()
        self.assertIsNone(self.store.archived_lineage(dead,latest["data"],latest["snapshotId"]))

class FencedBackgroundSaveTests(unittest.TestCase):
    def test_fenced_head_compare_and_swap(self):
        with tempfile.TemporaryDirectory() as root:
            store=WorldStore(root)
            try:
                a=store.save(sample(90))
                b=store.save(sample(85),expected_head=a)
                self.assertGreater(b,a)
                with self.assertRaisesRegex(ValueError,"fenced snapshot head"): store.save(sample(80),expected_head=a)
                self.assertEqual(store.load()["snapshotId"],b)
                self.assertEqual(store.load()["data"]["world"]["creatures"][0]["health"],85)
                with store.db:
                    store.db.execute("UPDATE snapshots SET digest='bad' WHERE id=?",(b,))
                with self.assertRaisesRegex(ValueError,"fenced snapshot head"): store.save(sample(80),expected_head=b)
            finally: store.close()

    def test_exact_head_delta_repair_preserves_identity(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as root:
            store=WorldStore(root)
            try:
                with patch.dict("os.environ",{"NEONOCEAN_BACKGROUND_DELTA_AUDIT":"1"}):
                    a=store.save(sample(90),now=100)
                    b=store.save(sample(85),now=101)
                self.assertEqual(store.db.execute("SELECT COUNT(*) FROM snapshot_deltas WHERE target_id=?",(b,)).fetchone()[0],1)
                with store.db: store.db.execute("UPDATE snapshots SET payload=? WHERE id=?",(b"broken",b))
                self.assertEqual(store.load()["snapshotId"],a)
                before=store.db.execute("SELECT payload FROM snapshots WHERE id=?",(b,)).fetchone()[0]
                raw,digest=store.exact_head_repair_candidate(b)
                self.assertNotEqual(raw,before)
                self.assertEqual(store.db.execute("SELECT payload FROM snapshots WHERE id=?",(b,)).fetchone()[0],before)
                self.assertEqual(store.repair_head_payload(b),b)
                self.assertEqual(store.load()["snapshotId"],b)
                self.assertEqual(store.load()["savedAt"],101)
                self.assertEqual(store.load()["data"]["world"]["creatures"][0]["health"],85)
                with self.assertRaises(ValueError): store.repair_head_payload(b)
            finally: store.close()
