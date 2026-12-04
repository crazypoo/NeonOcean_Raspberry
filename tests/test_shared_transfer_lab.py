import copy
import sqlite3
import tempfile
import unittest
from pathlib import Path
from services import shared_identity as keys, shared_transaction as tx
from services import shared_transfer_plan as planner
from services.shared_transfer_lab import Lab, audit_pair
from test_world_migration import fixture, UID

REPO=Path(__file__).resolve().parents[1]

def data(populated):
    d=fixture("atlantic","atlantic_shelf",populated)
    d["world"]["installed_specs"]={}
    d["foodWebRevision"]=1
    mass=12.5 if populated else 0
    if populated: d["world"]["creatures"][0]["structural_mass"]=mass
    from test_shared_runtime import calibration_fixture
    d["balance"].update(calibration_fixture(body=mass,digest=2 if populated else 0,
                        gut=3 if populated else 0,mineral=d["ecology"]["nutrients"]/.014))
    d["balance"].update(boundaryMode="open",bodyShadowMasses={UID:mass} if populated else {})
    return d

def snapshot(value,sid):
    return {"data":value,"snapshotId":sid,"headSnapshotId":sid,"savedAt":1000,"recovered":False}

class SharedTransferLabTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.ak,self.a,ap=keys.device(self.root/"identity-a")
        self.bk,self.b,bp=keys.device(self.root/"identity-b")
        self.pins={self.a:ap,self.b:bp}
        self.src,self.dst=data(True),data(False)
        self.txid="a"*64
    def plan(self):
        return planner.plan(snapshot(self.src,1),snapshot(self.dst,2),UID,REPO,
                source_owner=self.a,target_owner=self.b,source_epoch="1"*64,
                target_epoch="2"*64,request_id=self.txid,now=1001)
    def open(self,side,initial=None):
        return Lab(self.root/("lab-a" if side==self.a else "lab-b"),
                   self.ak if side==self.a else self.bk,self.pins,initial)
    def proof(self,plan,phase):
        return keys.sign(self.ak,tx.transcript(plan["intent"],phase)).hex()
    def test_conservative_preflight_and_conservation(self):
        before=copy.deepcopy((self.src,self.dst))
        p=self.plan()
        self.assertTrue(p["candidate"],p.get("reasons"))
        self.assertEqual((self.src,self.dst),before)
        self.assertFalse(p["ecologyWrites"])
        self.assertEqual(p["manifest"]["moved"],{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(p["sourceAfter"]["world"]["creatures"],[])
        self.assertEqual(p["targetAfter"]["world"]["creatures"][0]["uuid"],UID)
        self.dst["life"]["mode"]="pet"
        self.assertIn("protected_mode",self.plan()["reasons"])
        self.dst["life"]["mode"]="natural"
        self.dst["ecology"]["temperature"]=40
        self.assertIn("water_conditions",self.plan()["reasons"])
    def test_partition_recovery_and_duplicate_credit(self):
        p=self.plan();prepare=self.proof(p,"prepare");commit=self.proof(p,"commit")
        a,b=self.open(self.a,self.src),self.open(self.b,self.dst)
        try:
            self.assertEqual(a.stage(p,prepare),"prepared")
            self.assertEqual(b.stage(p,prepare),"prepared")
            self.assertEqual(audit_pair(a,b,self.txid)["liveCopies"],1)
            with self.assertRaises(ValueError): b.credit(self.txid,prepare,commit)
            ack=b.prepared(self.txid)
            export=a.debit(self.txid,ack,commit)
            self.assertEqual(a.head()["world"]["creatures"],[])
            self.assertEqual(b.head()["world"]["creatures"],[])
            self.assertEqual(a.status(self.txid)["phase"],"debited")
            state=audit_pair(a,b,self.txid)
            self.assertEqual(state["liveCopies"],0)
            self.assertEqual(state["inTransit"],1)
            self.assertEqual(state["heldMass"],{"digest":2,"gut":3,"body":12.5})
            with self.assertRaises(ValueError): a.abort_source(self.txid)
        finally: a.close();b.close()
        a,b=self.open(self.a),self.open(self.b)
        try:
            self.assertEqual(a.debit(self.txid,ack,commit),export)
            imported=b.credit(self.txid,export,commit)
            self.assertEqual(b.credit(self.txid,export,commit),imported)
            self.assertEqual(audit_pair(a,b,self.txid)["inTransit"],0)
            self.assertEqual(a.settle(self.txid,imported),"settled")
            self.assertEqual(audit_pair(a,b,self.txid)["liveCopies"],1)
            self.assertEqual(len(b.head()["world"]["creatures"]),1)
            self.assertEqual(b.head()["world"]["creatures"][0]["uuid"],UID)
            self.assertEqual(planner.totals(b.head()),{"digest":2,"gut":3,"body":12.5})
            self.assertFalse(a.status(self.txid)["productionApplied"])
        finally: a.close();b.close()
    def test_abort_and_atomic_debit_fault(self):
        p=self.plan();prepare=self.proof(p,"prepare");commit=self.proof(p,"commit")
        a,b=self.open(self.a,self.src),self.open(self.b,self.dst)
        try:
            a.stage(p,prepare);b.stage(p,prepare)
            ack=b.prepared(self.txid)
            a.db.execute("CREATE TRIGGER fail_debit BEFORE UPDATE ON transfer WHEN NEW.phase='debited' BEGIN SELECT RAISE(ABORT,'injected'); END")
            with self.assertRaises(sqlite3.IntegrityError): a.debit(self.txid,ack,commit)
            self.assertEqual(a.head(),self.src)
            self.assertEqual(a.status(self.txid)["phase"],"prepared")
            self.assertEqual(a.db.execute("SELECT COUNT(*) FROM evidence WHERE phase='exported'").fetchone()[0],0)
            abort=a.abort_source(self.txid)
            self.assertEqual(b.abort_target(self.txid,abort),"aborted")
            with self.assertRaises(ValueError): a.debit(self.txid,ack,commit)
            self.assertEqual(b.head(),self.dst)
            self.assertEqual(audit_pair(a,b,self.txid)["liveCopies"],1)
        finally: a.close();b.close()


class SharedBreedingPreviewTests(unittest.TestCase):
    OTHER="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    PARENT="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"

    def setUp(self):
        self.src,self.dst=data(True),data(True)
        c=self.dst["world"]["creatures"][0]
        c["uuid"]=self.OTHER
        row=self.dst["life"]["lineage"].pop(UID)
        row["uuid"]=self.OTHER
        self.dst["life"]["lineage"][self.OTHER]=row
        self.dst["balance"]["bodyShadowMasses"]={self.OTHER:12.5}
        for d,sex in ((self.src,"male"),(self.dst,"female")):
            d["life"]["breeding_enabled"]=True
            c=d["world"]["creatures"][0]
            c.update(sex=sex,parents=[],stage="adult",protected=False,health=90,
                     satiety=80,energy=80,stress=10,brooding=False,partner_uuid="",
                     action="cruise",cooldown_until=0,reproductive_ready_at=0,breeding_age_until=0)
            d["life"]["lineage"][c["uuid"]]["sex"]=sex

    def preview(self):
        from services.shared_eligibility import breeding_preview
        return breeding_preview(snapshot(self.src,1),snapshot(self.dst,2),UID,self.OTHER,REPO,now=1001)

    def test_breeding_rendezvous_commits_native_eligible_resident_only(self):
        from services import shared_v2_store as v2, shared_v2_capsule as cap
        from services.shared_boundary_encounter import breeding_target
        from services.world_store import WorldStore
        self.src["world"]["creatures"][0]["pos"]={"$vec2":[1250,220]}
        self.dst["world"]["creatures"][0]["pos"]={"$vec2":[30,220]}
        self.assertEqual(breeding_target(snapshot(self.src,1),snapshot(self.dst,2),UID,REPO,side="left",now=1001),self.OTHER)
        self.assertIsNone(breeding_target(snapshot(self.src,1),snapshot(self.dst,2),UID,REPO,side="right",now=1001))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"source";dst=root/"target"
            ak,aid,ap=keys.device(root/"a");bk,bid,bp=keys.device(root/"b")
            pins={aid:ap,bid:bp}
            for path,value,key in ((src,self.src,ak),(dst,self.dst,bk)):
                store=WorldStore(path)
                try: store.save(value,now=1000)
                finally: store.close()
                v2.enroll(path,key,confirmation=v2.CONFIRM)
            def read(path):
                store=WorldStore(path,readonly=True)
                try: return store.load()
                finally: store.close()
            source=read(src)
            selected=v2.select_offer(dst,bk,aid,source,"b"*64,REPO,confirmation=v2.CONFIRM,now=1001,entry_side="left",breeding_only=True)
            self.assertEqual(selected["offer"]["body"]["breedingTarget"],self.OTHER)
            mixed=v2.select_offer(dst,bk,aid,source,"b"*64,REPO,confirmation=v2.CONFIRM,now=1001,entry_side="left",ecology_cycle=True)
            self.assertEqual(mixed,selected)
            bad=copy.deepcopy(selected["offer"])
            bad["body"]["breedingTarget"]="f"*8+"-ffff-4fff-8fff-"+"f"*12
            with self.assertRaises(ValueError): cap.read_offer(bad,pins)
            body=bad["body"]
            before=read(src)
            with self.assertRaises(ValueError):
                v2.export(src,ak,pins,cap.signed("offer",body,bk),selected["targetSnapshot"],REPO,confirmation=v2.CONFIRM,now=1001)
            self.assertEqual(read(src),before)
            capsule=v2.export(src,ak,pins,selected["offer"],selected["targetSnapshot"],REPO,confirmation=v2.CONFIRM,now=1001)
            receipt=v2.import_resident(dst,bk,pins,capsule,REPO,confirmation=v2.CONFIRM,now=1002)
            self.assertEqual(v2.import_resident(dst,bk,pins,capsule,REPO,confirmation=v2.CONFIRM,now=1003),receipt)
            arrived=read(dst)["data"]
            self.assertEqual({c["uuid"] for c in arrived["world"]["creatures"]},{UID,self.OTHER})
            self.assertEqual(arrived["life"]["pairs"],self.dst["life"]["pairs"])
            self.assertEqual(arrived["life"]["broods"],self.dst["life"]["broods"])
            self.assertEqual(read(src)["data"]["world"]["creatures"],[])
            self.assertEqual(planner.totals(arrived),{"digest":4,"gut":6,"body":25})
            # The actual committed immigrant is not available for immediate
            # return/forward migration while the local encounter is pending.
            from services.shared_eligibility import active_rendezvous,preview
            from services.shared_boundary_encounter import pending_mate_claims,breeding_receiver_ready
            actor=next(c for c in arrived["world"]["creatures"] if c["uuid"]==UID)
            hint=active_rendezvous(arrived,actor)
            self.assertIsNotNone(hint)
            self.assertEqual(hint["target"],self.OTHER)
            self.assertIn("active_local_encounter",preview(read(dst),read(src),UID,REPO,1002,returning=True)["reasons"])
            self.assertEqual(pending_mate_claims(arrived),{self.OTHER})
            from services.shared_boundary_encounter import arrival_rendezvous
            opening=selected["targetSnapshot"]["data"]
            self.assertEqual(arrival_rendezvous(opening,selected["offer"]["body"],actor),hint)
            for changes in ({"pos":{"$vec2":[640,220]}},{"brooding":True},
                            {"satiety":40},{"partner_uuid":UID},{"stress":60}):
                late=copy.deepcopy(opening)
                late["world"]["creatures"][0].update(changes)
                self.assertIsNone(arrival_rendezvous(late,selected["offer"]["body"],actor))
            late=copy.deepcopy(opening);late["life"]["breeding_enabled"]=False
            self.assertIsNone(arrival_rendezvous(late,selected["offer"]["body"],actor))
            third={**selected["offer"]["body"],"subject":"eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"}
            self.assertFalse(breeding_receiver_ready(read(dst),third,REPO,now=1002))
            # No permanent reservation. Expired or disabled hints release
            # the local preference without inventing a successful mating.
            expired=copy.deepcopy(arrived)
            expired["life"]["clock"]=hint["until"]
            self.assertEqual(pending_mate_claims(expired),set())
            disabled=copy.deepcopy(arrived)
            disabled["life"]["breeding_enabled"]=False
            self.assertEqual(pending_mate_claims(disabled),set())
            store=WorldStore(dst,readonly=True)
            try:
                store.db.execute("BEGIN")
                self.assertEqual(v2.resident_purpose_counts(store.db,aid,bid),{"pursuit":0,"defense":0,"school":0,"territory":0,"breeding":1,"migration":0})
                self.assertEqual(v2.resident_purpose_counts(store.db,bid,aid),{"pursuit":0,"defense":0,"school":0,"territory":0,"breeding":0,"migration":0})
            finally: store.close()

    def test_supported_whale_rendezvous_binds_species_without_creating_offspring(self):
        from services import shared_v2_store as v2, shared_v2_capsule as cap
        from services.shared_boundary_encounter import breeding_target, breeding_receiver_ready
        from services.world_store import WorldStore
        for species in ("blue_whale","orca"):
            with self.subTest(species=species), tempfile.TemporaryDirectory() as tmp:
                source,target=copy.deepcopy(self.src),copy.deepcopy(self.dst)
                for d,x in ((source,1250),(target,30)):
                    c=d["world"]["creatures"][0]
                    c["spec"]["id"]=species;c["pos"]={"$vec2":[x,220]}
                    d["life"]["lineage"][c["uuid"]]["species_id"]=species
                self.assertEqual(breeding_target(snapshot(source,1),snapshot(target,2),UID,REPO,side="left",now=1001),self.OTHER)
                root=Path(tmp);src=root/"source";dst=root/"target"
                ak,aid,ap=keys.device(root/"a");bk,bid,bp=keys.device(root/"b")
                pins={aid:ap,bid:bp}
                for path,value,key in ((src,source,ak),(dst,target,bk)):
                    store=WorldStore(path)
                    try: store.save(value,now=1000)
                    finally: store.close()
                    v2.enroll(path,key,confirmation=v2.CONFIRM)
                def read(path):
                    store=WorldStore(path,readonly=True)
                    try: return store.load()
                    finally: store.close()
                selected=v2.select_offer(dst,bk,aid,read(src),"b"*64,REPO,confirmation=v2.CONFIRM,now=1001,entry_side="left",breeding_only=True)
                offer=selected["offer"];body=cap.read_offer(offer,pins)
                self.assertEqual(body["breedingSpecies"],species)
                self.assertTrue(breeding_receiver_ready(read(dst),body,REPO,now=1001))
                self.assertFalse(breeding_receiver_ready(read(dst),{**body,"breedingSpecies":"humpback_whale"},REPO,now=1001))
                bad=cap.signed("offer",{**body,"breedingSpecies":"humpback_whale"},bk)
                with self.assertRaises(ValueError):
                    v2.export(src,ak,pins,bad,selected["targetSnapshot"],REPO,confirmation=v2.CONFIRM,now=1001)
                capsule=v2.export(src,ak,pins,offer,selected["targetSnapshot"],REPO,confirmation=v2.CONFIRM,now=1001)
                v2.import_resident(dst,bk,pins,capsule,REPO,confirmation=v2.CONFIRM,now=1002)
                arrived=read(dst)["data"]
                self.assertEqual({c["uuid"] for c in arrived["world"]["creatures"]},{UID,self.OTHER})
                self.assertEqual(arrived["life"]["pairs"],target["life"]["pairs"])
                self.assertEqual(arrived["life"]["broods"],target["life"]["broods"])
                self.assertEqual(planner.totals(arrived),{"digest":4,"gut":6,"body":25})

    def test_breeding_prerequisites_never_authorize_birth(self):
        before=copy.deepcopy((self.src,self.dst))
        p=self.preview()
        self.assertTrue(p["candidate"],p["reasons"])
        self.assertFalse(p["breedingAllowed"])
        self.assertFalse(p["ecologyWrites"])
        self.assertEqual((self.src,self.dst),before)
        self.dst["life"]["breeding_enabled"]=False
        self.assertIn("breeding_disabled",self.preview()["reasons"])
        self.dst["life"]["breeding_enabled"]=True
        self.dst["world"]["creatures"][0]["stress"]=60
        self.assertIn("parent_not_ready",self.preview()["reasons"])

    def test_breeding_rejects_unfit_water_on_either_owner(self):
        for data in (self.src,self.dst):
            for field,value in (("oxygen",39),("quality",44),("temperature",29),("environment_enabled",False)):
                with self.subTest(field=field,owner="source" if data is self.src else "target"):
                    e=data["ecology"]
                    old=e[field]
                    e[field]=value
                    try:
                        before=copy.deepcopy((self.src,self.dst))
                        result=self.preview()
                        self.assertIn("breeding_water_conditions",result["reasons"])
                        self.assertFalse(result["candidate"])
                        self.assertEqual((self.src,self.dst),before)
                    finally: e[field]=old
        self.assertTrue(self.preview()["candidate"])

    def test_known_cross_world_parent_refs_reject_half_siblings(self):
        for d in (self.src,self.dst):
            c=d["world"]["creatures"][0]
            c["parents"]=[self.PARENT]
            d["life"]["lineage"][c["uuid"]]["parents"]=[self.PARENT]
            d["life"]["lineage"][self.PARENT]={"uuid":self.PARENT,"parents":[],"children":[UID,self.OTHER],"species_id":"humpback_whale","removed_at":1}
        self.assertIn("close_relative",self.preview()["reasons"])

    def test_ancestry_requires_matching_retained_records(self):
        from services.shared_eligibility import _known_ancestors
        c={"parents":[self.PARENT]}
        local={UID:{"uuid":UID,"parents":[self.PARENT]}}
        with self.assertRaisesRegex(ValueError,"missing"):
            _known_ancestors(UID,c,local,{})
        other={self.PARENT:{"uuid":self.PARENT,"parents":[]}}
        self.assertEqual(_known_ancestors(UID,c,local,other),{self.PARENT})
        local[self.PARENT]={"uuid":self.PARENT,"parents":[self.OTHER]}
        with self.assertRaisesRegex(ValueError,"conflict"):
            _known_ancestors(UID,c,local,other)

    def test_offspring_preview_reversed_endpoints_and_existing_identity(self):
        from services.shared_eligibility import offspring_preview
        args={"source_owner":"a"*64,"target_owner":"b"*64,"source_epoch":"1"*64,"target_epoch":"2"*64,"request_id":"5"*64,"now":1001}
        a,b=snapshot(self.src,1),snapshot(self.dst,2)
        first=offspring_preview(a,b,UID,self.OTHER,REPO,**args)
        self.assertTrue(first["candidate"],first["reasons"])
        self.assertFalse(first["birthAllowed"])
        self.assertEqual(first["proposal"]["body"]["childOwner"],args["target_owner"])
        reverse=offspring_preview(b,a,self.OTHER,UID,REPO,source_owner=args["target_owner"],target_owner=args["source_owner"],
                                  source_epoch=args["target_epoch"],target_epoch=args["source_epoch"],request_id=args["request_id"],now=1001)
        self.assertEqual(first["proposal"],reverse["proposal"])
        child=first["proposal"]["body"]["childUUID"]
        self.dst["life"]["lineage"][child]={"uuid":child,"children":[],"parents":[],"removed_at":1}
        repeated=offspring_preview(a,b,UID,self.OTHER,REPO,**args)
        self.assertFalse(repeated["candidate"])
        self.assertIn("offspring_identity_conflict",repeated["reasons"])
        self.assertIsNone(repeated["proposal"])

    def test_offline_reservation_bridge(self):
        from services.shared_eligibility import reserve_offspring_preview
        from services.shared_birth_reservation import Reservations
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ak,a,ap=keys.device(root/"a")
            bk,b,bp=keys.device(root/"b")
            pins={a:ap,b:bp}
            left=Reservations(root/"left",ak,pins)
            right=Reservations(root/"right",bk,pins)
            try:
                args={"source_owner":a,"target_owner":b,"source_epoch":"1"*64,
                      "target_epoch":"2"*64,"request_id":"5"*64,"now":1001}
                before=copy.deepcopy((self.src,self.dst))
                def reserve(journal):
                    return reserve_offspring_preview(journal,snapshot(self.src,1),snapshot(self.dst,2),
                                                    UID,self.OTHER,REPO,**args)
                x,y=reserve(left),reserve(right)
                self.assertTrue(x["candidate"],x["reasons"])
                self.assertEqual(x["proposal"],y["proposal"])
                self.assertFalse(left.acknowledge(x["proposal"],y["reservationProof"])["birthAllowed"])
                right.acknowledge(y["proposal"],x["reservationProof"])
                self.assertEqual(left.status(),right.status())
                self.assertEqual((self.src,self.dst),before)
            finally:
                left.close();right.close()
