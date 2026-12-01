import tempfile
import unittest
from pathlib import Path
from services.display_settings import DisplaySettings, STATUS
from services.neonpack import atomic_json

class DisplaySettingsTests(unittest.TestCase):
    def test_revision_rollback(self):
        with tempfile.TemporaryDirectory() as root:
            now=[100]
            service=DisplaySettings(Path(root)/"settings",root,lambda:now[0])
            frame=bytes([2,1,1,1])+bytes(4)
            service.write(frame)
            self.assertEqual(STATUS.unpack(service.status())[:5],(2,1,1,1,1))
            with self.assertRaises(ValueError): service.write(frame)
            now[0]=121
            self.assertEqual(STATUS.unpack(service.status())[:5],(2,0,0,0,2))
            self.assertEqual(DisplaySettings(Path(root)/"settings",root).read()["orientation"],0)
    def test_ack_and_restart(self):
        with tempfile.TemporaryDirectory() as root:
            import time
            service=DisplaySettings(Path(root)/"settings",root)
            service.write(bytes([2,1,0,2])+bytes(4))
            atomic_json(Path(root)/"health.json",{"displayV2":{"version":2,"revision":1,"aspect":0,"orientation":2}})
            self.assertEqual(STATUS.unpack(service.status()),(2,0,2,2,1,0,2))
            self.assertFalse(DisplaySettings(Path(root)/"settings",root).read()["pending"])
