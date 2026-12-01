import tempfile
import unittest
from deployment.display_mode import ModeTransaction

class PhysicalDisplayTests(unittest.TestCase):
    def test_stage_expire_confirm_and_identity(self):
        with tempfile.TemporaryDirectory() as root:
            now=[100]
            row={"name":"HDMI-1","connected":True,"activeMode":"1920x1080","activeRate":"60.00","rotation":"normal","modes":[["1920x1080","60.00"],["1280x720","60.00"]]}
            drm={"connectors":[{"connector":"card0-HDMI-A-1","status":"connected","edidValid":True,"edidSha256":"a"*64}]}
            def run(cmd,**kwargs):
                row.update(activeMode=cmd[cmd.index("--mode")+1],activeRate=cmd[cmd.index("--rate")+1],rotation=cmd[cmd.index("--rotate")+1])
            tx=ModeTransaction(root,{"NEONOCEAN_PHYSICAL_DISPLAY_CONTROL":"1"},lambda:now[0],lambda:{"available":True,"backend":"x11","outputs":[row]},lambda:drm,lambda:{"spiDevices":[]},run)
            self.assertTrue(tx.stage("1280x720","60.00","90"))
            self.assertEqual(row["rotation"],"left")
            now[0]=121
            self.assertTrue(tx.recover())
            self.assertEqual(row["activeMode"],"1920x1080")
            self.assertTrue(tx.stage("1280x720","60.00","270"))
            tx.confirm()
            self.assertIsNone(tx.read()["pending"])
            drm["connectors"][0]["edidSha256"]="b"*64
            with self.assertRaises(ValueError): tx.restore()
    def test_disabled(self):
        with tempfile.TemporaryDirectory() as root:
            tx=ModeTransaction(root,{})
            with self.assertRaises(ValueError): tx.inspect()
