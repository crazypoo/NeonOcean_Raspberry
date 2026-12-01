import unittest
from deployment.display_probe import parse_xrandr, parse_wlr

class DisplayBackendTests(unittest.TestCase):
    def test_xrandr_current_not_preferred(self):
        rows=parse_xrandr("HDMI-1 connected primary 1920x1080+0+0\n   1920x1080 60.00*\n   3840x2160 30.00+\nDP-1 disconnected\n")
        self.assertEqual(rows[0]["activeMode"],"1920x1080")
        self.assertIsNone(rows[1]["activeMode"])
    def test_wayland_current_only(self):
        rows=parse_wlr('[{"name":"HDMI-A-1","enabled":true,"modes":[{"width":3840,"height":2160,"preferred":true},{"width":1920,"height":1080,"current":true}]}]')
        self.assertEqual(rows[0]["activeMode"],"1920x1080")
