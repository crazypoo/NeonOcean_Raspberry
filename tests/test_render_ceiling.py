import tempfile
import time
import unittest
from pathlib import Path
from services.render_ceiling import RenderCeiling,FRAME,STATUS
from services.neonpack import atomic_json

class RenderCeilingTests(unittest.TestCase):
    def test_revision_and_actual(self):
        with tempfile.TemporaryDirectory() as root:
            service=RenderCeiling(Path(root)/"settings",root)
            service.write(FRAME.pack(2,1,800,0))
            self.assertEqual(STATUS.unpack(service.status()),(2,800,1,0,0))
            with self.assertRaises(ValueError): service.write(FRAME.pack(2,1,640,0))
            with self.assertRaises(ValueError): service.write(FRAME.pack(2,1,801,1))
            atomic_json(Path(root)/"health.json",{"renderCeilingV2":{"revision":1,"width":800,"actualWidth":640,"applied":True}})
            self.assertEqual(STATUS.unpack(service.status()),(2,800,1,640,1))
            service.write(FRAME.pack(2,1,0,1))
            self.assertEqual(STATUS.unpack(service.status()),(2,0,2,0,0))
