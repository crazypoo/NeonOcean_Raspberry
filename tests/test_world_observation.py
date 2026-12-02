import json
import tempfile
import unittest
from pathlib import Path
from services.world_observation import read_observation

class ObservationScopeTests(unittest.TestCase):
    def test_only_fresh_matching_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"health.json"
            manifest={"active":"legacy","revision":7,"activationEpoch":9}
            scope={"worldId":"legacy","worldEpoch":9}
            health={"worldScope":scope,"frameWorldScope":scope,"timestamp":100,"observation":{"revision":2,"centerX":640,"centerY":360,"zoom":1},"displayV1":{"headless":False}}
            def read(value=health,state=manifest,now=101):
                path.write_text(json.dumps(value))
                return read_observation(state,tmp,now)
            self.assertTrue(read()["frameReady"])
            self.assertFalse(read(dict(health,frameWorldScope={"worldId":"old","worldEpoch":9}))["frameReady"])
            self.assertFalse(read(dict(health,displayV1={"headless":True}))["frameReady"])
            self.assertFalse(read(dict(health,displayV1={"headless":False,"renderSuspended":True}))["frameReady"])
            self.assertIsNone(read(dict(health,displayV1={})))
            self.assertIsNone(read(state=dict(manifest,activationEpoch=10)))
            self.assertIsNone(read(state=dict(manifest,pending={"op":"world_switch"})))
            self.assertIsNone(read(state=dict(manifest,last={"state":"activating"})))
            self.assertIsNone(read(now=106))
            self.assertIsNone(read(dict(health,observation={"revision":2,"centerX":640,"centerY":360,"zoom":99})))


    def test_observation_overview_is_bounded_and_redacted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"health.json"
            manifest={"active":"legacy","revision":7,"activationEpoch":9}
            scope={"worldId":"legacy","worldEpoch":9}
            overview={"mode":"follow","targetStatus":"tracking","visibleCount":2,"totalCount":5,"targetUUID":"private"}
            health={"worldScope":scope,"frameWorldScope":scope,"timestamp":100,"observation":{"revision":2,"centerX":640,"centerY":360,"zoom":2,"overview":overview},"displayV1":{"headless":False}}
            def read():
                path.write_text(json.dumps(health))
                return read_observation(manifest,tmp,101)
            self.assertEqual(read()["overview"],{"mode":"follow","targetStatus":"tracking","visibleCount":2,"totalCount":5})
            overview["visibleCount"]=6
            self.assertIsNone(read())
            overview["visibleCount"]=2
            overview["targetStatus"]="dead"
            self.assertIsNone(read())
            overview["targetStatus"]="tracking"
            overview["totalCount"]=True
            self.assertIsNone(read())
