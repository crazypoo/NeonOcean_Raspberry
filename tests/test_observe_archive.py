import copy
import sqlite3
import unittest
from services.background_events import create,append
from services.observe_archive import project, history_page, validate_history, growth_sample, learning_summary

UID="12345678-1234-4234-8234-123456789abc"
OTHER="12345678-1234-4234-8234-123456789abd"
class ObserveArchiveTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        create(self.db)
        self.row={"uuid":UID,"species_id":"neon_fish","born_at":1,"death_at":None}
        self.c={"uuid":UID,"age_seconds":50,"health":80,"stage":"juvenile"}
        self.data={"world":{"creatures":[self.c],"visuals":{UID:{"growth":.7}}},
                   "life":{"clock":100,"lineage":{UID:self.row},"events":[]}}
    def tearDown(self):
        self.db.close()
    def event(self,kind,uid,seq,at,sid=1):
        append(self.db,{"life":{"events":[{"type":kind,"uuid":uid,"sequence":seq,"life_time":at,"text":"private","partner_uuid":OTHER}]}},sid)
    def read(self):
        return project(self.db,self.data,1,UID,self.row)
    def test_retained_read_only_subject_and_cutoff(self):
        for seq in range(1,16):
            self.event("creature.life.milestone",UID,seq,seq)
        self.event("creature.life.birth",OTHER,20,20)
        self.event("creature.eco.strike",UID,21,21)
        self.event("creature.life.birth",UID,22,22,2)
        old=copy.deepcopy(self.data)
        out=self.read()
        self.assertEqual(out["retainedTotal"],15)
        self.assertEqual(len(out["events"]),12)
        self.assertEqual(out["events"][0]["sequence"],15)
        self.assertEqual(set(out["events"][0]),{"kind","sequence","lifeTime"})
        self.assertFalse(out["historyComplete"])
        self.assertEqual(out["current"]["growthFactor"],.7)
        self.assertEqual(self.data,old)
    def test_living_absent_migration_and_death_are_distinct(self):
        self.assertEqual(self.read()["state"],"living")
        self.data["world"]["creatures"]=[]
        self.assertEqual(self.read()["state"],"unknown")
        self.row.update(removed_at=50,migration_to="other")
        self.assertEqual(self.read()["state"],"migrated")
        self.row.pop("removed_at");self.row.pop("migration_to")
        self.row.update(death_at=75,age_at_death=300)
        out=self.read()
        self.assertEqual(out["state"],"deceased")
        self.assertEqual(out["ageAtDeath"],300)
        self.assertIsNone(out["current"])
    def test_invalid_time_and_conflicting_resident(self):
        self.row["death_at"]=50
        self.assertIsNone(self.read())
        self.data["world"]["creatures"]=[]
        self.row["death_at"]=150
        self.assertIsNone(self.read())
    def test_no_event_is_not_full_history(self):
        out=self.read()
        self.assertEqual(out["events"],[])
        self.assertFalse(out["historyComplete"])

    def test_history_pinned_filter_and_windows(self):
        self.data["life"]["clock"]=40*86400
        now=self.data["life"]["clock"]
        for seq,days in enumerate([.5,2,6,20,35],1):
            self.event("creature.life.milestone",UID,seq,now-days*86400)
        self.event("creature.life.birth",UID,6,now-60)
        self.event("creature.life.birth",OTHER,7,now-60)
        self.event("creature.life.birth",UID,8,now+1)
        self.event("creature.life.birth",UID,9,now-1,2)
        scope={"worldId":"legacy","worldEpoch":2}
        cmd={"op":"observe_history_v1","uuid":UID,"offset":0,"limit":2,"kind":"creature.life.milestone",**scope}
        validate_history(cmd,scope)
        first=history_page(self.db,self.data,1,cmd)
        self.assertEqual(first["total"],5)
        self.assertEqual(first["nextOffset"],2)
        self.assertEqual(first["simulationWindows"],{"1":1,"7":3,"30":4})
        self.assertEqual([e["sequence"] for e in first["events"]],[5,4])
        cmd.update(offset=2,snapshotId=1)
        validate_history(cmd,scope)
        self.assertEqual([e["sequence"] for e in history_page(self.db,self.data,1,cmd)["events"]],[3,2])
        cmd.update(offset=4)
        self.assertIsNone(history_page(self.db,self.data,1,cmd)["nextOffset"])
        cmd.update(offset=0,kind="all")
        self.assertEqual(history_page(self.db,self.data,1,cmd)["total"],6)
    def test_recorded_calendar_utc_and_unknown_dates(self):
        from datetime import datetime,timezone
        def stamp(day):
            return datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()
        def record(seq,when):
            append(self.db,{"life":{"events":[{"type":"creature.life.milestone","uuid":UID,"sequence":seq,"life_time":seq}]}},1,recorded_at=when)
        # 2026-12-02 is Wednesday; Monday is in the preceding month.
        record(1,None)
        record(2,stamp("2026-11-30T10:00:00"))
        record(3,stamp("2026-12-01T10:00:00"))
        record(4,stamp("2026-12-02T09:00:00"))
        record(5,stamp("2026-12-03T09:00:00"))
        record(4,stamp("2026-12-02T10:00:00"))
        cmd={"uuid":UID,"offset":0,"limit":12,"kind":"all"}
        page=history_page(self.db,self.data,1,cmd,stamp("2026-12-02T12:00:00"))
        self.assertEqual(page["recordedCalendar"]["counts"],{"day":1,"week":3,"month":2})
        self.assertEqual(page["recordedCalendar"]["known"],3)
        self.assertEqual(page["recordedCalendar"]["unknown"],2)
        by_seq={e["sequence"]:e for e in page["events"]}
        self.assertNotIn("recordedAt",by_seq[1])
        self.assertNotIn("recordedAt",by_seq[5])
        self.assertEqual(by_seq[4]["recordedAt"],stamp("2026-12-02T09:00:00"))
        self.assertEqual(page["simulationWindows"],{"1":5,"7":5,"30":5})

    def test_zone_calendar_dst_and_noncausal_evidence(self):
        from datetime import datetime,timezone
        from services.observe_archive import calendar_zone
        def stamp(value): return datetime.fromisoformat(value).replace(tzinfo=timezone.utc).timestamp()
        for seq,when in enumerate(("2026-03-08T04:30:00","2026-03-08T05:30:00","2026-03-08T13:00:00"),1):
            append(self.db,{"life":{"events":[{"type":"creature.life.milestone","uuid":UID,"sequence":seq,"life_time":seq}]}},1,recorded_at=stamp(when))
        cmd={"uuid":UID,"offset":0,"limit":12,"kind":"all","timezone":"America/New_York"}
        page=history_page(self.db,self.data,1,cmd,stamp("2026-03-08T16:00:00"))
        self.assertEqual(page["recordedCalendar"]["counts"]["day"],2)
        self.assertEqual(page["recordedCalendar"]["timezone"],"America/New_York")
        self.assertEqual(page["simulationWindows"]["1"],3)
        for invalid in ("../UTC","/etc/passwd","not/a/zone",None):
            with self.assertRaises(ValueError): calendar_zone(invalid)
        self.c.update(action="feed",energy=50,stress=10,satiety=45)
        evidence=self.read()["behaviorEvidence"]
        self.assertEqual(evidence,{"scope":"committed_action_context","action":"feed","causal":False,"energy":50,"stress":10,"satiety":45})
        self.c["action"]="private free text"
        self.assertNotIn("behaviorEvidence",self.read())

    def test_migration_receipts_are_subject_and_snapshot_scoped(self):
        self.db.execute("CREATE TABLE observe_migration_history(snapshot_id INTEGER,uid TEXT,direction TEXT,recorded_at REAL,life_clock REAL,reason TEXT)")
        self.db.executemany("INSERT INTO observe_migration_history VALUES(?,?,?,?,?,?)",[(1,UID,"arrival",1000,20,"manual"),(2,UID,"departure",2000,40,"seasonal"),(1,OTHER,"departure",1000,30,"manual")])
        out=self.read()["migrationHistory"]
        self.assertFalse(out["complete"])
        self.assertEqual(out["items"],[{"snapshotId":1,"direction":"arrival","recordedAt":1000,"lifeTime":20,"reason":"manual"}])

    def test_shared_migration_evidence_is_separate_and_correlated(self):
        from services.shared_transaction import canonical
        self.db.execute("CREATE TABLE observe_migration_history(snapshot_id INTEGER,uid TEXT,direction TEXT,recorded_at REAL,life_clock REAL,reason TEXT)")
        self.db.execute("CREATE TABLE shared_offline_apply_v1(id TEXT,intent BLOB,phase TEXT,receipt TEXT,applied_head INTEGER)")
        self.db.executemany("INSERT INTO observe_migration_history VALUES(?,?,?,?,?,?)",[
            (1,UID,"arrival",1000,20,"manual"),(1,UID,"departure",1100,25,"shared_offline"),
            (2,UID,"arrival",1200,30,"shared_offline"),(1,OTHER,"arrival",1300,30,"shared_offline")])
        body={"version":1,"kind":"migration_intent","id":"1"*64,"source":"2"*64,"target":"3"*64,
              "sourceEpoch":"4"*64,"targetEpoch":"5"*64,"sourceRevision":1,"targetRevision":1,
              "subject":UID,"species":"neon_fish","payloadDigest":"6"*64}
        self.db.execute("INSERT INTO shared_offline_apply_v1 VALUES(?,?,?,?,?)",
                        (body["id"],canonical(body),"exported","a"*128,1))
        out=self.read()
        self.assertEqual([r["reason"] for r in out["migrationHistory"]["items"]],["manual"])
        self.assertEqual(out["sharedMigrationHistory"],{"scope":"disposable_shared_ownership_transfers",
            "complete":False,"items":[{"snapshotId":1,"direction":"departure","recordedAt":1100,
            "lifeTime":25,"reason":"shared_offline"}]})
        self.db.execute("UPDATE shared_offline_apply_v1 SET phase='staged'")
        self.assertNotIn("sharedMigrationHistory",self.read())
        self.assertEqual(len(self.read()["migrationHistory"]["items"]),1)
        self.db.execute("UPDATE shared_offline_apply_v1 SET phase='exported',intent=?",
                        (canonical(dict(body,subject=OTHER)),))
        self.assertNotIn("sharedMigrationHistory",self.read())
        self.db.execute("DELETE FROM shared_offline_apply_v1")
        self.assertNotIn("sharedMigrationHistory",self.read())

    def test_selected_steering_receipt_requires_current_tick_and_exact_action(self):
        self.c.update(action="feed",energy=50,stress=10,satiety=45)
        self.data["world"]["regionRuntime"]={"tick":42}
        self.data["world"]["observeDecisions"]={UID:{"action":"feed","reason":"compatible_food","tick":41}}
        self.assertEqual(self.read()["decisionEvidence"],{"scope":"selected_steering_branch","action":"feed","reason":"compatible_food","tick":41})
        receipt=self.data["world"]["observeDecisions"][UID]
        receipt["tick"]=40
        self.assertNotIn("decisionEvidence",self.read())
        receipt.update(tick=41,reason="air_due")
        self.assertNotIn("decisionEvidence",self.read())

    def test_runtime_occurrence_calendar_never_backfills_legacy(self):
        event={"type":"creature.life.birth","uuid":UID,"sequence":1,"life_time":5}
        receipt={"uuid":UID,"kind":event["type"],"lifeTime":5,"occurredAt":100}
        append(self.db,{"world":{"observeEventTimes":{"1":receipt}},"life":{"events":[event]}},1,recorded_at=200)
        append(self.db,{"life":{"events":[dict(event,sequence=2)]}},1,recorded_at=250)
        append(self.db,{"world":{"observeEventTimes":{"3":dict(receipt,uuid=OTHER)}},"life":{"events":[dict(event,sequence=3)]}},1,recorded_at=260)
        cmd={"uuid":UID,"offset":0,"limit":12,"kind":"all"}
        page=history_page(self.db,self.data,1,cmd,300)
        by_seq={x["sequence"]:x for x in page["events"]}
        self.assertEqual(by_seq[1]["occurredAt"],100)
        self.assertEqual(by_seq[1]["recordedAt"],200)
        self.assertNotIn("occurredAt",by_seq[2])
        self.assertNotIn("occurredAt",by_seq[3])
        self.assertEqual(page["occurrenceCalendar"]["known"],1)
        self.assertEqual(page["occurrenceCalendar"]["unknown"],2)
        self.assertEqual(page["recordedCalendar"]["known"],3)

    def test_history_fences_and_bounds(self):
        scope={"worldId":"legacy","worldEpoch":2}
        cmd={"op":"observe_history_v1","uuid":UID,"offset":0,"limit":12,"kind":"all",**scope}
        for patch in ({"offset":1},{"limit":13},{"limit":True},{"kind":"creature.eco.strike"},{"worldEpoch":3},{"worldEpoch":True},{"snapshotId":True},{"uuid":"../world.sqlite3"},{"raw":True}):
            with self.subTest(patch=patch):
                with self.assertRaises(ValueError): validate_history(dict(cmd,**patch),scope)

    def test_growth_samples_preserve_actual_clocks_and_values(self):
        before=copy.deepcopy(self.data)
        sample=growth_sample(self.data,7,1700000000,UID)
        self.assertEqual(sample,{"snapshotId":7,"savedAt":1700000000,"lifeClock":100,"ageSeconds":50,"stage":"juvenile","healthIndex":80,"growthFactor":.7})
        self.assertIsNone(growth_sample(self.data,7,1700000000,OTHER))
        self.assertEqual(self.data,before)
        self.c["age_seconds"]=float("nan")
        self.assertIsNone(growth_sample(self.data,7,1700000000,UID))
    def test_actual_cognition_summary_no_private_regions_or_strength(self):
        self.c["spec"]={"id":"neon_fish"}
        self.data["world"].update(elapsed=100,regionRuntime={"tick":10})
        self.data["ecology"]={"clock":100}
        self.data["cognition"]={"version":1,"rows":{UID:{
            "visit:1":{"kind":"visit","region":1,"at":30,"tick":2,"count":3,"strength":.4},
            "visit:2":{"kind":"visit","region":2,"at":40,"tick":3,"count":5,"strength":.5},
            "food:1":{"kind":"food","region":1,"at":50,"tick":4,"count":2,"strength":.6}}}}
        old=copy.deepcopy(self.data)
        out=self.read()["learning"]
        self.assertEqual(out,{"scope":"retained_world_local_memory","complete":False,"items":[{"kind":"food","retainedCount":2},{"kind":"visit","retainedCount":8}]})
        self.assertEqual(old,self.data)
        self.data["cognition"]["rows"][UID]["food:1"]["count"]=256
        self.assertIsNone(learning_summary(self.data,UID))
    def test_future_event_excluded_from_archive_count(self):
        self.event("creature.life.birth",UID,1,101)
        self.event("creature.life.milestone",UID,2,90)
        out=self.read()
        self.assertEqual(out["retainedTotal"],1)
        self.assertEqual(len(out["events"]),1)
