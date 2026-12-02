import copy
import sqlite3
import unittest
from services.background_events import create,append
from services.observe_archive import project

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
