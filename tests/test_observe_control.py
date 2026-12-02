import json
import tempfile
import unittest
from pathlib import Path
from services.observe_control import validate,queue,status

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

    def test_rendered_receipt_requires_actual_matching_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);scope={"worldId":"legacy","worldEpoch":7}
            manifest={"active":"legacy","revision":7}
            health={"worldScope":scope,"frameWorldScope":scope,"timestamp":100,"enginePid":5,
                    "displayV1":{"headless":False},"observation":{"revision":1,"centerX":640,"centerY":360,"zoom":1}}
            (root/"health.json").write_text(json.dumps(health))
            queued=queue(root,manifest,{"op":"observe_camera_v1","mode":"auto",**scope},101)
            cmd={"op":"observe_camera_status_v1","request":queued["request"],**scope}
            self.assertFalse(status(root,manifest,cmd,102)["rendered"])
            receipt={"version":1,**scope,"request":queued["request"],"mode":"auto","enginePid":5,"drawnAt":102}
            path=root/"observe-camera-rendered.json";path.write_text(json.dumps(receipt))
            self.assertTrue(status(root,manifest,cmd,103)["rendered"])
            for patch in ({"enginePid":6},{"worldEpoch":8},{"mode":"manual"},{"drawnAt":105},{"request":"b"*32}):
                path.write_text(json.dumps(dict(receipt,**patch)))
                self.assertFalse(status(root,manifest,cmd,103)["rendered"])
            path.write_text(json.dumps(receipt))
            self.assertFalse(status(root,manifest,cmd,120)["rendered"])
            self.assertFalse(status(root,dict(manifest,pending={"op":"world_switch"}),cmd,103)["rendered"])
            with self.assertRaises(ValueError): status(root,manifest,dict(cmd,request="../private"),103)
