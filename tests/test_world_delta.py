import unittest
from services.world_delta import query, validate


class FakeEngine:
    def world_changes(self, cursor, values=False):
        assert values
        self.cursor = cursor
        return {"session":"1:2","revision":"4","vector":["4","5","6"],
                "fields":[1,0,0,0,0,0],"vitals":{"reset":cursor is None,"ids":["a"],"rows":[1]*8}}


class WorldDeltaTest(unittest.TestCase):
    def test_baseline_and_increment(self):
        engine=FakeEngine()
        first=query(engine,{"op":"world_delta"})
        self.assertTrue(first["available"])
        self.assertTrue(first["vitals"]["reset"])
        next_result=query(engine,{"op":"world_delta","cursor":first["cursor"]})
        self.assertFalse(next_result["vitals"]["reset"])
        self.assertEqual(engine.cursor["revision"],"4")
    def test_bad_cursors(self):
        for vector in ([1,"2","3"],["1","2"],["1","2","9223372036854775808"],["01","2","3"]):
            with self.assertRaises(ValueError):
                validate({"op":"world_delta","cursor":{"session":"1:2","vector":vector}})
        with self.assertRaises(ValueError):
            validate({"op":"world_delta","write":True})
    def test_unavailable(self):
        self.assertFalse(query(None,{"op":"world_delta"})["available"])

    def test_managed_read_carries_world_epoch(self):
        class ScopedEngine(FakeEngine):
            def world_changes(self,cursor,values=False,context=None):
                self.context=context
                return super().world_changes(cursor,values)
        engine=ScopedEngine()
        context={"worldId":"legacy","worldEpoch":9}
        self.assertTrue(query(engine,{"op":"world_delta"},context)["available"])
        self.assertEqual(engine.context,context)
