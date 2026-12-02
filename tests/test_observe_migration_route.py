import sqlite3
import unittest
from services import observe_migration as route

UID="12345678-1234-4234-8234-123456789abc"
OTHER="12345678-1234-4234-8234-123456789abd"

class MigrationRouteTests(unittest.TestCase):
    def test_atomic_roundtrip_and_subject_fence(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as temp:
            a,b,c=[Path(temp)/(x+".db") for x in "abc"]
            db=sqlite3.connect(a)
            db.execute("ATTACH DATABASE ? AS target",(str(b),))
            with db:
                db.execute("BEGIN IMMEDIATE")
                route.transfer(db,UID,4,8,"atlantic_shelf","arctic_shelf",1000,"manual")
            self.assertIsNone(route.read(db,3,UID))
            self.assertIsNone(route.read(db,4,OTHER))
            self.assertEqual(len(route.read(db,4,UID)["items"]),1)
            db.close()
            db=sqlite3.connect(b)
            db.execute("ATTACH DATABASE ? AS target",(str(c),))
            with db:
                db.execute("BEGIN IMMEDIATE")
                route.transfer(db,UID,9,2,"arctic_shelf","pacific_kelp",1100,"seasonal")
            self.assertEqual([x["ordinal"] for x in route.read(db,9,UID)["items"]],[1,2])
            db.execute("BEGIN IMMEDIATE")
            route.transfer(db,UID,10,3,"pacific_kelp","arctic_shelf",1200,"manual")
            db.rollback()
            self.assertEqual(len(route.read(db,10,UID)["items"]),2)
            db.close()
            db=sqlite3.connect(c)
            self.assertEqual(len(route.read(db,2,UID)["items"]),2)
            self.assertEqual(len(route.read(db,3,UID)["items"]),2)
            db.close()

    def test_missing_old_history_not_invented_and_bounded(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("ATTACH DATABASE ':memory:' AS target")
        with db:
            for i in range(35):
                src,dst=("atlantic_shelf","arctic_shelf") if i%2==0 else ("arctic_shelf","atlantic_shelf")
                route.transfer(db,UID,i+1,i+1,src,dst,1000+i,"manual")
        out=route.read(db,35,UID)
        self.assertFalse(out["complete"])
        self.assertEqual(len(out["items"]),24)
        self.assertEqual(out["items"][-1]["ordinal"],35)
