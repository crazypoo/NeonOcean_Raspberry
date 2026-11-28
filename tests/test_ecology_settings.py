import tempfile
import unittest
from pathlib import Path
from services.ecology_settings import EcologySettings,STATUS
from services.neonpack import atomic_json
class EcologySettingsTests(unittest.TestCase):
    def test_wire_persistence_and_readback(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            s=EcologySettings(p/"ecology",p)
            self.assertEqual(STATUS.unpack(s.status())[:5],(1,1,1,1,0))
            s.write(bytes([1,1,2,0,2,0,0,0,0]))
            with self.assertRaises(ValueError): s.write(bytes([1,1,2,0,2,0,0,0,0]))
            with self.assertRaises(ValueError): s.write(bytes([1,1,3,0,2,1,0,0,0]))
            atomic_json(p/"health.json",{"ecologyRevision":1,"lifeMode":"pet","breedingEnabled":True,"territoryEnabled":True,"courtshipPairs":2,"broods":3,"births":4,"clashes":5})
            self.assertEqual(STATUS.unpack(EcologySettings(p/"ecology",p).status()),(1,2,0,2,1,1,1,3,0,2,3,4,5))
            self.assertEqual(len(s.status()),20)
