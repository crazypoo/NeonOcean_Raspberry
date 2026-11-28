import tempfile
import struct
import unittest
from pathlib import Path
from services.ecology_settings import EcologySettings
from services.neonpack import atomic_json
class CombatSettingsTests(unittest.TestCase):
    def test_revision_and_legacy_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            s=EcologySettings(p/"settings",p)
            original=s.status()
            s.write_combat(bytes([1,1,3,0,0,0,0]))
            self.assertEqual(s.status(),original)
            with self.assertRaises(ValueError): s.write_combat(bytes([1,1,3,0,0,0,0]))
            with self.assertRaises(ValueError): s.write_combat(bytes([1,1,4,1,0,0,0]))
            atomic_json(p/"health.json",{"combatRevision":1,"combatIntensity":3,"combatEnabled":True,"combatStrikes":5,"combatDefenses":6,"combatInterventions":7})
            self.assertEqual(struct.unpack("<BBIBBBHHH",s.combat_status()),(1,3,1,1,1,1,5,6,7))
