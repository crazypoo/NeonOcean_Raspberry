import json
import tempfile
import unittest
from pathlib import Path
from services.observe_control import validate,queue

class ObserveControlTests(unittest.TestCase):
    def test_strict_camera_scope_and_mode(self):
        scope={"worldId":"legacy","worldEpoch":7}
        cmd={"op":"observe_camera_v1","mode":"auto",**scope}
        validate(cmd,scope)
        for patch in ({"worldEpoch":True},{"worldEpoch":8},{"mode":"unknown"},{"uuid":"private"},{"teleport":True}):
            with self.assertRaises(ValueError): validate(dict(cmd,**patch),scope)
        validate(dict(cmd,mode="follow",uuid="12345678-1234-4234-8234-123456789abc"),scope)
        with self.assertRaises(ValueError): validate(dict(cmd,mode="follow",uuid="../world.sqlite3"),scope)
    def test_queue_requires_fresh_foreground_frame_and_limits_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);scope={"worldId":"legacy","worldEpoch":7}
            manifest={"active":"legacy","revision":7}
            health={"worldScope":scope,"frameWorldScope":scope,"timestamp":100,"enginePid":5,
                    "displayV1":{"headless":False},"observation":{"revision":1,"centerX":640,"centerY":360,"zoom":1}}
            path=root/"health.json";path.write_text(json.dumps(health))
            cmd={"op":"observe_camera_v1","mode":"auto",**scope}
            result=queue(root,manifest,cmd,101)
            self.assertTrue(result["queued"])
            self.assertNotIn("uuid",result)
            record=json.loads((root/"observe-camera.json").read_text())
            self.assertEqual(record["enginePid"],5)
            self.assertEqual(record["request"],result["request"])
            with self.assertRaises(ValueError): queue(root,manifest,cmd,102)
            health["displayV1"]["headless"]=True
            path.write_text(json.dumps(health))
            with self.assertRaises(ValueError): queue(root,manifest,cmd,104)
            health["displayV1"]["headless"]=False
            path.write_text(json.dumps(health))
            with self.assertRaises(ValueError): queue(root,manifest,cmd,106)
            self.assertEqual(json.loads((root/"observe-camera.json").read_text()),record)
