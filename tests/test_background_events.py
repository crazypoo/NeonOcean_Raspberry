import sqlite3
import unittest
from services.background_events import create,append,page

class BackgroundOutboxTests(unittest.TestCase):
    def test_idempotent_save_and_recovery(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        create(db)
        event={"type":"creature.life.birth","uuid":"00000000-0000-4000-8000-000000000001","sequence":1,"life_time":5}
        data={"life":{"events":[event]}}
        append(db,data,1)
        append(db,data,2)
        rows,total=page(db,"legacy",2,0,20)
        self.assertEqual(total,1)
        self.assertEqual(rows[0]["snapshotId"],1)
        self.assertTrue(rows[0]["eventId"].startswith("legacy:"))
        append(db,{"life":{"events":[dict(event,sequence=2,life_time=8)]}},3)
        self.assertEqual(page(db,"legacy",3,0,20)[1],2)
        append(db,data,4,recovery_source=1)
        self.assertEqual(page(db,"legacy",4,0,20)[0],rows)
        self.assertNotEqual(page(db,"other",4,0,20)[0][0]["eventId"],rows[0]["eventId"])
    def test_transaction_rollback_and_legacy(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        create(db)
        with db: append(db,{"life":{"events":[{"type":"creature.life.birth"}]}},1)
        self.assertEqual(page(db,"legacy",1,0,20)[1],0)
        db.execute("BEGIN")
        append(db,{"life":{"events":[{"type":"creature.life.birth","uuid":"00000000-0000-4000-8000-000000000001","sequence":1,"life_time":5}]}},2)
        db.rollback()
        self.assertEqual(page(db,"legacy",2,0,20)[1],0)

    def test_foreign_backup_history_and_numeric_dedupe(self):
        from services.background_events import restore_history
        source=sqlite3.connect(":memory:")
        dest=sqlite3.connect(":memory:")
        self.addCleanup(source.close); self.addCleanup(dest.close)
        create(source); create(dest)
        event={"type":"creature.life.birth","uuid":"00000000-0000-4000-8000-000000000001","sequence":1,"life_time":5}
        append(source,{"life":{"events":[event]}},1)
        append(source,{"life":{"events":[dict(event,sequence=2,life_time=6)]}},2)
        append(dest,{"life":{"events":[dict(event,sequence=3,life_time=7)]}},3)
        restore_history(dest,source,1,4)
        append(dest,{"life":{"events":[dict(event,life_time=5.0)]}},4)
        rows,total=page(dest,"legacy",4,0,20)
        self.assertEqual(total,1)
        self.assertEqual(rows[0]["eventId"],page(source,"legacy",1,0,20)[0][0]["eventId"])
        self.assertEqual(rows[0]["snapshotId"],4)
    def test_attached_schema_isolation(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("ATTACH DATABASE ':memory:' AS target")
        create(db);create(db,"target")
        event={"type":"creature.life.birth","uuid":"00000000-0000-4000-8000-000000000001","sequence":1,"life_time":5}
        append(db,{"life":{"events":[event]}},1,schema="target")
        self.assertEqual(page(db,"legacy",1,0,20)[1],0)
        self.assertEqual(db.execute("SELECT count(*) FROM target.background_event_outbox").fetchone()[0],1)

    def test_event_feed_baseline_continuation_and_recovery(self):
        from services.background_events import stream
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        create(db)
        base=stream(db,"legacy",1,None,1)
        self.assertTrue(base["baseline"])
        event={"type":"creature.life.birth","uuid":"00000000-0000-4000-8000-000000000001","sequence":1,"life_time":5}
        append(db,{"life":{"events":[event,dict(event,sequence=2,life_time=6)]}},2)
        first=stream(db,"legacy",2,base["cursor"],1)
        self.assertTrue(first["hasMore"])
        self.assertEqual(first["events"][0]["sequence"],1)
        last=stream(db,"legacy",2,first["cursor"],1)
        self.assertFalse(last["hasMore"])
        self.assertEqual(last["events"][0]["sequence"],2)
        self.assertEqual(stream(db,"legacy",2,last["cursor"],1)["events"],[])
        append(db,{"life":{"events":[event]}},3,recovery_source=1)
        self.assertEqual(stream(db,"legacy",3,last["cursor"],1)["error"],"history_changed")
    def test_retention_gap(self):
        from unittest.mock import patch
        from services.background_events import stream
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        create(db)
        cursor=stream(db,"legacy",1,None,1)["cursor"]
        event={"type":"creature.life.birth","uuid":"00000000-0000-4000-8000-000000000001","sequence":1,"life_time":5}
        with patch("services.background_events.LIMIT",2):
            append(db,{"life":{"events":[dict(event,sequence=i,life_time=i) for i in range(1,5)]}},2)
        self.assertEqual(stream(db,"legacy",2,cursor,1)["error"],"history_gap")

    def test_cursor_across_autoincrement_gap(self):
        from services.background_events import stream
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        create(db)
        event={"type":"creature.life.birth","uuid":"00000000-0000-4000-8000-000000000001","sequence":1,"life_time":5}
        append(db,{"life":{"events":[event]}},1)
        db.execute("INSERT OR IGNORE INTO background_event_outbox(event_key,snapshot_id,kind,creature,sequence,life_time) SELECT event_key,snapshot_id,kind,creature,sequence,life_time FROM background_event_outbox")
        cursor=stream(db,"legacy",1,None,1)["cursor"]
        append(db,{"life":{"events":[dict(event,sequence=2,life_time=6)]}},2)
        result=stream(db,"legacy",2,cursor,1)
        self.assertTrue(result["available"])
        self.assertEqual([row["sequence"] for row in result["events"]],[2])
        self.assertEqual(stream(db,"legacy",1,cursor,1)["error"],"unavailable")


    def test_shared_breeding_outbox_requires_exact_parent_order_and_child_identity(self):
        from services.background_events import decode_encounter,encounter_payload
        father="00000000-0000-4000-8000-000000000001"
        mother="00000000-0000-4000-8000-000000000002"
        child="00000000-0000-4000-8000-000000000003"
        base={"sharedRequest":"a"*64,"sharedActor":father,"sharedTarget":mother,
              "parents":[mother,father],"life_time":5}
        db=sqlite3.connect(":memory:");self.addCleanup(db.close)
        create(db)
        for seq,kind,uid,outcome in ((1,"creature.life.brood",mother,"conception"),
                                    (2,"creature.life.birth",child,"birth"),
                                    (3,"creature.life.brood_loss",mother,"brood_loss")):
            event={**base,"type":kind,"uuid":uid,"sequence":seq}
            raw=encounter_payload(event)
            self.assertEqual(decode_encounter(raw,kind,uid)["outcome"],outcome)
            self.assertIsNone(encounter_payload({**event,"parents":[father,mother]}))
            with db: append(db,{"life":{"events":[event]}},seq,recorded_at=100+seq)
        self.assertEqual(db.execute("SELECT count(*) FROM background_event_outbox WHERE shared_encounter IS NOT NULL").fetchone()[0],3)
        self.assertIsNone(encounter_payload({**base,"type":"creature.life.birth","uuid":father}))

    def test_shared_encounter_projection_is_committed_and_retained(self):
        from services.background_events import decode_encounter,restore_history
        db=sqlite3.connect(":memory:");other=sqlite3.connect(":memory:")
        self.addCleanup(db.close);self.addCleanup(other.close)
        create(db);create(other);db.commit()
        actor="00000000-0000-4000-8000-000000000001";target="00000000-0000-4000-8000-000000000002"
        event={"type":"creature.eco.capture","uuid":actor,"sequence":1,"life_time":5,"target":target,
               "sharedRequest":"a"*64,"sharedActor":actor,"sharedTarget":target,"sharedOutcome":"killed"}
        data={"life":{"events":[event]}}
        db.execute("BEGIN");append(db,data,1,recorded_at=100);db.rollback()
        self.assertEqual(db.execute("SELECT count(*) FROM background_event_outbox").fetchone()[0],0)
        with db: append(db,data,1,recorded_at=100);append(db,data,2,recorded_at=101)
        row=db.execute("SELECT snapshot_id,shared_encounter FROM background_event_outbox").fetchone()
        self.assertEqual(row[0],1)
        self.assertEqual(decode_encounter(row[1],event["type"],actor)["outcome"],"killed")
        with other: restore_history(other,db,1,3)
        self.assertEqual(other.execute("SELECT shared_encounter FROM background_event_outbox").fetchone()[0],row[1])
        with db: append(db,{"life":{"events":[dict(event,sequence=2,sharedActor=target)]}},2)
        self.assertEqual(db.execute("SELECT count(*) FROM background_event_outbox WHERE shared_encounter IS NOT NULL").fetchone()[0],1)
