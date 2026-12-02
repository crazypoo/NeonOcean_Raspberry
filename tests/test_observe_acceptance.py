import json
import os
import tempfile
import unittest
from pathlib import Path
from tools import observe_access as access, observe_soak as soak, observe_acceptance as joint

def health():
    return {"timestamp":100,"enginePid":123,"worldScope":{"worldId":"test","worldEpoch":1},
            "observation":{"access":{"available":True,"album":False}}}

class ObserveAcceptanceTests(unittest.TestCase):
    def test_local_mailbox_scope_and_staleness(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/"health.json").write_text(json.dumps(health()))
            token=access.queue(root,"follow",now=101)
            command=json.loads((root/"observe-access.json").read_text())
            self.assertEqual(command["request"],token)
            self.assertEqual(command["scope"],health()["worldScope"])
            self.assertEqual(command["enginePid"],123)
            self.assertEqual((root/"observe-access.json").stat().st_mode&0o777,0o600)
            for action,at in (("feed",101),("next",101),("follow",107)):
                with self.assertRaises(ValueError): access.queue(root,action,now=at)
            root.chmod(0o755)
            with self.assertRaises(ValueError): access.private_runtime(root)

    def test_symlink_health_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/"elsewhere.json").write_text(json.dumps(health()))
            (root/"health.json").symlink_to(root/"elsewhere.json")
            with self.assertRaises(OSError): access.read_health(root,101)

    def test_soak_fixture_and_fail_closed(self):
        def sample(i):
            return {"timestamp":100+i*2,"enginePid":123,"worldScope":{"worldId":"test","worldEpoch":1},
                    "fps":25,"memoryBytes":1000000,"rssBytes":2000000,"temperatureTenths":650,
                    "thermalLevel":0,"memoryLevel":0,"saveErrors":0,"completedSimSteps":i*60,"droppedSimSeconds":0,
                    "throttled":0,"displayV1":{"renderSuspended":False},
                    "observation":{"budget":{"stillPending":False,"stillWorker":False,"browserWorker":False,
                    "browserOpen":False,"readbackAttempts":i,"readbackRejected":0,"readbackMaxUs":2000,
                    "savedStills":i,"browserReads":i,"browserReady":i,"browserMaxUs":20000,
                    "timelineItems":8,"thumbnailPixels":192*108}}}
        rows=[sample(i) for i in range(901)]
        self.assertTrue(soak.evaluate(rows)["pass"]) # synthetic evaluator test only
        self.assertFalse(soak.evaluate(rows[:20])["pass"])
        rows[-1]["throttled"]=1
        self.assertFalse(soak.evaluate(rows)["pass"])
        rows[-1]["throttled"]=0
        rows[-1]["rssBytes"]+=128*1024*1024
        self.assertFalse(soak.evaluate(rows)["pass"])
        self.assertFalse(soak.evaluate([{},{}])["pass"])

    def test_blank_joint_template_cannot_pass(self):
        with tempfile.TemporaryDirectory() as temp:
            result=joint.verify(joint.template(),Path(temp),{},b"")
            self.assertFalse(result["pass"])
            self.assertTrue(result["manualAttestationRequired"])
            self.assertIn("ios_wifi_follow_render_receipt: pending or failed",result["failures"])
