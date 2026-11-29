import json
import struct
import tempfile
import unittest
from pathlib import Path
from services.ecology_settings import EcologySettings

class LifetimeSettingsTests(unittest.TestCase):
    def test_revision_range_and_ack(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            s=EcologySettings(p/"eco",p)
            self.assertEqual(struct.unpack("<BHIBHB",s.lifetime_status()),(1,1,0,0,0,0))
            frame=lambda scale,rev: struct.pack("<BBHI",1,1,scale,rev)
            for scale in (0,366,65535):
                with self.assertRaises(ValueError): s.write_lifetime(frame(scale,0))
            s.write_lifetime(frame(365,0))
            with self.assertRaises(ValueError): s.write_lifetime(frame(1,0))
            self.assertEqual(EcologySettings(p/"eco",p).read_lifetime(),{"revision":1,"scale":365})
            (p/"health.json").write_text(json.dumps({"lifeTimeScale":365,"lifetimeRevision":1}))
            self.assertEqual(struct.unpack("<BHIBHB",s.lifetime_status()),(1,365,1,1,365,1))
            s.write_lifetime(frame(1,1))
            self.assertEqual(struct.unpack("<BHIBHB",s.lifetime_status()),(1,1,2,0,365,1))
