import unittest
from services.feeding import (
    Feeding, BEGIN_FRAME, DATA_FRAME, ACK_FRAME, BEGIN, STREAM, END,
    OK, BUSY, INVALID, EXPIRED, ORDER, ENGINE, LIMITED,
)


class FeedingTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.drops = []
        self.feed = Feeding(self.drop, lambda: self.now)

    def drop(self, rid, kind, count, x):
        self.drops.append((rid, kind, count, x))
        return count

    def begin(self, sid=1, owner="phone", kind=0):
        return ACK_FRAME.unpack(self.feed.handle(owner, BEGIN_FRAME.pack(1, BEGIN, sid, kind)))

    def data(self, seq, total, op=STREAM, sid=1, x=500, owner="phone"):
        raw = DATA_FRAME.pack(1, op, sid, seq, total, x, 90, 0)
        return ACK_FRAME.unpack(self.feed.handle(owner, raw))

    def test_world_epoch_fences_begin_and_stream(self):
        import struct
        context={"worldId":"legacy","worldEpoch":7}
        calls=[]
        def drop(rid,kind,count,x,context):
            calls.append((count,dict(context)))
            return count
        self.feed=Feeding(drop,lambda:self.now,world_context=lambda:dict(context))
        self.assertEqual(self.begin()[3],INVALID)
        def scoped(sid,epoch):
            return ACK_FRAME.unpack(self.feed.handle("phone",BEGIN_FRAME.pack(1,BEGIN,sid,0)+struct.pack("<I",epoch)))[3]
        self.assertEqual(scoped(1,6),EXPIRED)
        self.assertEqual(scoped(1,7),OK)
        self.assertEqual(self.data(1,2)[3],OK)
        self.assertEqual(calls,[(2,{"worldId":"legacy","worldEpoch":7})])
        context.update(worldId="other",worldEpoch=8)
        self.assertEqual(self.data(2,4)[3],EXPIRED)
        self.assertEqual(len(calls),1)
        self.assertEqual(scoped(2,7),EXPIRED)
        self.assertEqual(scoped(2,8),OK)

    def test_cumulative_and_duplicates(self):
        self.assertEqual(self.begin()[3], OK)
        first = self.data(1, 6)
        self.assertEqual(first[5:], (6, 6))
        self.assertEqual(self.data(1, 6), first)
        self.assertEqual(self.data(3, 10)[5:], (10, 10))
        self.assertEqual([d[2] for d in self.drops], [6, 4])
        self.assertEqual(self.data(2, 8)[3], ORDER)

    def test_end_and_replay(self):
        self.begin()
        end = self.data(1, 4, END)
        self.assertEqual(self.data(1, 4, END), end)
        self.assertEqual(len(self.drops), 1)
        self.assertEqual(self.begin()[3], EXPIRED)

    def test_timeout_and_disconnect(self):
        self.begin()
        self.now = 0.5
        self.assertEqual(self.data(1, 3)[3], EXPIRED)
        self.assertFalse(self.drops)
        self.begin(2)
        self.feed.disconnect("phone")
        self.assertEqual(self.data(1, 3, sid=2)[3], EXPIRED)

    def test_owner_and_limits(self):
        self.begin()
        self.assertEqual(self.begin(2, "other")[3], BUSY)
        self.assertEqual(self.data(1, 3, owner="other")[3], BUSY)
        self.assertEqual(self.data(1, 33)[3], INVALID)
        self.assertEqual(self.data(1, 3, x=1001)[3], INVALID)
        self.assertEqual(self.data(1, 3)[3], OK)

    def test_engine_retry_same_id(self):
        ids = []
        def unreliable(rid, kind, count, x):
            ids.append(rid)
            if len(ids) == 1:
                raise OSError("reply lost")
            return count
        self.feed.drop = unreliable
        self.begin()
        self.assertEqual(self.data(1, 6)[3], ENGINE)
        self.assertEqual(self.data(2, 7)[3], ENGINE)
        self.assertEqual(self.data(1, 6)[5:], (6, 6))
        self.assertEqual(ids[0], ids[1])

    def test_capacity(self):
        self.feed.drop = lambda *_: 2
        self.begin()
        self.assertEqual(self.data(1, 8)[3:], (LIMITED, 1, 8, 2))
        self.assertEqual(self.data(1, 8)[6], 2)

    def test_malformed(self):
        self.assertEqual(ACK_FRAME.unpack(self.feed.handle("phone", b""))[3], INVALID)
        self.assertEqual(self.begin(kind=250)[3], INVALID)
        self.assertEqual(self.data(1, 2)[3], EXPIRED)

    def test_no_keepalive_from_duplicate(self):
        self.begin()
        self.data(1, 0)
        self.now = 0.4
        self.data(1, 0)
        self.now = 0.51
        self.assertEqual(self.data(2, 2)[3], EXPIRED)


if __name__ == "__main__":
    unittest.main()
