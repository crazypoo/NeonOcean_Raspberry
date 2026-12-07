import json
import tempfile
import unittest
from pathlib import Path
from deployment.diagnostics import safe_health, safe_coordinator

class DiagnosticPrivacyTests(unittest.TestCase):
    def test_only_recent_finite_allowlisted_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"health.json"
            p.write_text(json.dumps({"timestamp":100,"fps":28,"completedSimSteps":300,
                "worldId":"private-world","token":"secret","enginePid":42,"renderer":"private",
                "saveErrors":False,"tickMs":float("nan")}))
            self.assertEqual(safe_health(p,102),{"fps":28,"completedSimSteps":300,"stale":False,"timestamp":100,"sampleAgeSeconds":2})
            self.assertEqual(safe_health(p,111),{"stale":True})
            self.assertEqual(safe_health(p,99),{"stale":True})
            p.write_bytes(b"x"*65537)
            self.assertEqual(safe_health(p,102),{})
            p.write_text("[]")
            self.assertEqual(safe_health(p,102),{})
            p.unlink()
            self.assertEqual(safe_health(p,102),{})

    def test_coordinator_projection_is_allowlisted_and_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"coordinator-v1.json"
            p.write_text(json.dumps({"schemaVersion":1,"scheduler":{"schemaVersion":1,"tasks":{
                "science":{"state":"waiting","failures":2,"dueIn":3.5,"error":"private stack"},
                "shared":{"state":"failed","failures":99,"dueIn":-999999},
                "private-task":{"state":"failed","failures":4,"error":"secret"}}}}))
            self.assertEqual(safe_coordinator(p),{"schemaVersion":1,"tasks":{
                "science":{"state":"waiting","failures":2,"dueIn":3.5},
                "shared":{"state":"failed","dueIn":-86400.0}},
                "taskCount":2,"errorTotal":2,"nextDelay":-86400.0})
            p.write_text(json.dumps({"schemaVersion":1,"scheduler":{"schemaVersion":1,"tasks":[
                {"name":"science","running":False,"failures":1,"lastError":"private","dueIn":2.0},
                {"name":"shared","running":True,"failures":0,"lastError":None,"dueIn":0.0},
                {"name":"private-task","running":False,"failures":4,"lastError":"secret","dueIn":1.0}]},"errors":{"total":7,"errors":[{"detail":"secret"}]}}))
            self.assertEqual(safe_coordinator(p),{"schemaVersion":1,"tasks":{
                "science":{"state":"failed","failures":1,"dueIn":2.0},
                "shared":{"state":"running","dueIn":0.0}},
                "taskCount":2,"errorTotal":7,"nextDelay":0.0})
            p.write_text(json.dumps({"schemaVersion":2,"scheduler":{"schemaVersion":1,"tasks":{}}}))
            self.assertEqual(safe_coordinator(p),{})
            p.write_bytes(b"x"*65537)
            self.assertEqual(safe_coordinator(p),{})
