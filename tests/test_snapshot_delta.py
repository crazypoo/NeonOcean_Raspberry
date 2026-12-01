import sqlite3
import unittest
from services.snapshot_delta import create,append,verify,prune,digest
from services.neonpack import canonical

class SnapshotDeltaTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE snapshots(id INTEGER PRIMARY KEY,payload BLOB,digest TEXT)")
        create(self.db)
    def put(self,id,data):
        raw=canonical(data)
        self.db.execute("INSERT INTO snapshots VALUES(?,?,?)",(id,raw,digest(raw)))
        return id,raw,digest(raw)
    def test_verified_replay_and_corruption(self):
        a=self.put(1,{"world":{"large":"x"*4000,"clock":1,"remove":0},"life":{"rng":"1"}})
        b=self.put(2,{"world":{"large":"x"*4000,"clock":2},"life":{"rng":"2"}})
        self.assertTrue(append(self.db,a,*b))
        self.assertEqual(verify(self.db,2),b[1])
        self.db.execute("UPDATE snapshot_deltas SET payload=? WHERE target_id=2",(b"[]",))
        with self.assertRaises(ValueError): verify(self.db,2)
    def test_base_and_retention(self):
        a=self.put(1,{"large":"x"*4000,"clock":1})
        b=self.put(2,{"large":"x"*4000,"clock":2})
        self.assertFalse(append(self.db,(1,a[1],"bad"),*b))
        self.assertTrue(append(self.db,a,*b))
        self.db.execute("DELETE FROM snapshots WHERE id=1")
        prune(self.db)
        self.assertIsNone(verify(self.db,2))
    def test_no_delta_across_initial_boundary(self):
        b=self.put(1,{"clock":1})
        self.assertFalse(append(self.db,None,*b))
        self.assertIsNone(verify(self.db,1))

    def test_reconstruct_two_links_and_floor(self):
        from services.snapshot_delta import reconstruct
        a=self.put(1,{"large":"x"*4000,"clock":1})
        b=self.put(2,{"large":"x"*4000,"clock":2})
        c=self.put(3,{"large":"x"*4000,"clock":3})
        self.assertTrue(append(self.db,a,*b))
        self.assertTrue(append(self.db,b,*c))
        self.db.execute("UPDATE snapshots SET payload=? WHERE id IN (2,3)",(b"broken",))
        self.assertEqual(reconstruct(self.db,3),c[1])
        with self.assertRaises(ValueError): reconstruct(self.db,3,floor=2)
        self.db.execute("UPDATE snapshots SET digest='bad' WHERE id=3")
        with self.assertRaises(ValueError): reconstruct(self.db,3)
