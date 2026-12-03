import copy
import json
import unittest
from services import shared_events as e

SCOPE={"worldId":"legacy","worldEpoch":1}
def state(members=0,regions=(),layout=None):
    value={"available":True,"members":members,"regions":[{"region":r} for r in regions]}
    if layout is not None: value["displayLayout"]=layout
    return value

class SharedEventsTests(unittest.TestCase):
    def test_baseline_and_transitions(self):
        events=e.Events()
        first=events.sample(SCOPE,state(),100)
        self.assertEqual(first["events"],[])
        second=events.sample(SCOPE,state(1,["a"],{"x":1}),101)
        self.assertEqual([r["kind"] for r in second["events"]],["members_changed","regions_changed","layout_changed"])
        self.assertEqual(second,e.validate(second))
        self.assertEqual(second,events.sample(SCOPE,state(1,["a"],{"x":1}),102))
        self.assertNotIn('"region":',json.dumps(second))
        third=events.sample(SCOPE,state(1,["b"],{"x":2}),103)
        self.assertEqual([r["kind"] for r in third["events"]][-2:],["regions_changed","layout_changed"])
    def test_scope_and_unavailable_reset(self):
        events=e.Events()
        old=events.sample(SCOPE,state(),100)
        events.sample(SCOPE,state(1,["a"]),101)
        new=events.sample(dict(SCOPE,worldEpoch=2),state(1,["a"]),102)
        self.assertNotEqual(old["stream"],new["stream"])
        self.assertEqual(new["events"],[])
        self.assertIsNone(events.sample(None,state(),103))
        self.assertEqual(events.sample(SCOPE,state(),104)["events"],[])
    def test_ring_and_fresh_ids(self):
        events=e.Events()
        for index in range(20):
            feed=events.sample(SCOPE,state(index%2),100+index)
        self.assertEqual(len(feed["events"]),8)
        self.assertEqual([r["sequence"] for r in feed["events"]],list(range(12,20)))
        self.assertEqual(len({r["id"] for r in feed["events"]}),8)
        self.assertEqual(e.validate(feed),feed)
    def test_invalid_feed(self):
        events=e.Events()
        events.sample(SCOPE,state(),100)
        feed=events.sample(SCOPE,state(1,["a"]),101)
        for field,value in (("id","0"*64),("kind","migration"),("before",True),("after",5),("sampledAt",float("inf"))):
            bad=copy.deepcopy(feed);bad["events"][0][field]=value
            with self.assertRaises(ValueError): e.validate(bad)
        bad=copy.deepcopy(feed);bad["events"][1]["sequence"]=3
        with self.assertRaises(ValueError): e.validate(bad)


    def test_device_shared_status_legacy_current_and_fail_closed_readback(self):
        import os
        import tempfile
        import time
        from pathlib import Path
        from unittest.mock import patch
        from services.device import Device
        from services.worlds import Worlds
        from services import shared_status
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            master=root/"world";master.mkdir()
            runtime=root/"runtime";runtime.mkdir(mode=0o700)
            device=Device(master);device.worlds=Worlds(master)
            scope=device.worlds.context()
            cmd={"op":"shared_status_v1"}
            unavailable={"available":False,"version":1,"ecologyWrites":False}
            with patch.dict(os.environ,{"NEONOCEAN_RUNTIME_DIR":str(runtime),"NEONOCEAN_WORLD_ID":"legacy"},clear=True):
                self.assertEqual(device.command(cmd),unavailable)
                legacy={"members":1,"ecologyWrites":False}
                shared_status.publish(runtime,scope,legacy)
                expected={"available":True,"version":1,"state":"observation_only",
                          "members":1,"visitors":0,"visitorLimit":32,"regions":[],"ecologyWrites":False}
                self.assertEqual(device.command(cmd),expected)
                events=e.Events();events.sample(scope,state(),100)
                feed=events.sample(scope,state(1),101)
                shared_status.publish(runtime,scope,dict(legacy,eventFeed=feed))
                current=device.command(cmd)
                self.assertEqual(current,{**expected,"eventFeed":feed})
                # Legacy decoder ignores the newly optional field.
                self.assertEqual({k:current[k] for k in expected},expected)
                shared_status.publish(runtime,scope,dict(legacy,eventFeed={"events":[]}))
                self.assertEqual(device.command(cmd),expected)
                shared_status.publish(runtime,scope,dict(legacy,ecologyWrites=True))
                self.assertEqual(device.command(cmd),unavailable)
                shared_status.publish(runtime,scope,legacy,now=time.time()-8)
                self.assertEqual(device.command(cmd),unavailable)
                shared_status.publish(runtime,dict(scope,worldEpoch=scope["worldEpoch"]+1),legacy)
                self.assertEqual(device.command(cmd),unavailable)
                with self.assertRaises(ValueError):
                    device.command(dict(cmd,ecologyWrites=True))
