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
