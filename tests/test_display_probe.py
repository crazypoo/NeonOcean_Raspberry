import tempfile
import unittest
from pathlib import Path
from deployment.display_probe import inventory

class DisplayProbeTests(unittest.TestCase):
    def test_connected_advertised_not_active(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "card0-HDMI-A-1"
            p.mkdir()
            (p / "status").write_text("connected\n")
            (p / "modes").write_text("1920x1080\n480x320\n1920x1080\nbad\n")
            edid = bytearray(128)
            edid[:8] = bytes.fromhex("00ffffffffffff00")
            edid[127] = (-sum(edid[:127])) % 256
            (p / "edid").write_bytes(edid)
            item = inventory(Path(tmp))["connectors"][0]
            self.assertEqual(item["advertisedModes"], ["1920x1080", "480x320"])
            self.assertTrue(item["edidValid"])
            self.assertIsNone(item["activeMode"])
            edid[20] ^= 1
            (p / "edid").write_bytes(edid)
            self.assertFalse(inventory(Path(tmp))["connectors"][0]["edidValid"])

    def test_empty_disconnected_and_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(inventory(root)["connectors"], [])
            p = root / "card1-DSI-1"
            p.mkdir()
            (p / "status").write_text("disconnected")
            self.assertEqual(inventory(root)["connectors"][0]["advertisedModes"], [])
            (p / "status").write_text("invalid")
            self.assertEqual(inventory(root)["connectors"], [])

if __name__ == "__main__":
    unittest.main()
