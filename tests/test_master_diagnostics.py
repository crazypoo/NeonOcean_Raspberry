import json
import tempfile
import unittest
from pathlib import Path
from deployment.diagnostics import safe_health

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
