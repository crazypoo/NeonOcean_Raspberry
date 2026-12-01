import unittest
from deployment.display_monitor import DisplayMonitor
from deployment.diagnostics import safe_display

class DisplayMonitorTests(unittest.TestCase):
    def test_debounce_and_unknown(self):
        rows=[]
        monitor=DisplayMonitor(lambda:{"connectors":rows})
        self.assertIsNone(monitor.sample()["connected"])
        self.assertIsNone(monitor.sample()["connected"])
        rows.append({"connector":"card0-HDMI-A-1","status":"connected","advertisedModes":["1920x1080"],"edidSha256":None})
        self.assertFalse(monitor.sample()["settled"])
        self.assertTrue(monitor.sample()["connected"])
        rows[0]["status"]="disconnected"
        self.assertTrue(monitor.sample()["connected"])
        self.assertFalse(monitor.sample()["connected"])
        rows.clear()
        monitor.sample()
        self.assertIsNone(monitor.sample()["connected"])

    def test_sanitized_diagnostics(self):
        self.assertEqual(safe_display({"version":1,"backend":"X11","window":[480,320],"connected":False,"secret":"x","render":[0,720]}),{"version":1,"backend":"X11","window":[480,320],"connected":False})
