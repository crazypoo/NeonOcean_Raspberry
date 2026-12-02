import sqlite3
import unittest
from services import observe_migration as route

UID="12345678-1234-4234-8234-123456789abc"
OTHER="12345678-1234-4234-8234-123456789abd"

class MigrationRouteTests(unittest.TestCase):
    def test_atomic_roundtrip_and_subject_fence(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("ATTACH DATABASE ':memory:' AS target")
        with db:
            route.transfer(db,UID,4,8,"atlantic_shelf","arctic_shelf",1000,"manual")
        self.assertIsNone(route.read(db,3,UID))
        self.assertIsNone(route.read(db,4,OTHER))
        self.assertEqual(route.read(db,4,UID)["items"][0]["targetBiome"],"arctic_shelf")
        # Simulate the destination subsequently serving as source; copy its
        # own persisted route table into a new attached transaction.
        db.execute("ATTACH DATABASE ':memory:' AS third")
        db.execute("CREATE TABLE third.observe_route_v1 AS SELECT * FROM target.observe_route_v1")
        # Returning source now has the identical chain from the first commit.
        with db:
            route.transfer(db,UID,5,9,"arctic_shelf","atlantic_shelf",1100,"seasonal")
        chain=route.read(db,5,UID)["items"]
        self.assertEqual([x["ordinal"] for x in chain],[1,2])
        self.assertEqual(chain[0]["targetBiome"],chain[1]["sourceBiome"])
        before=route.read(db,5,UID)
        db.execute("BEGIN")
        route.transfer(db,UID,6,10,"atlantic_shelf","southern_open",1200,"manual")
        db.rollback()
        self.assertEqual(route.read(db,6,UID),before)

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
