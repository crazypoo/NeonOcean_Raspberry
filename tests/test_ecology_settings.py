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

    def test_independent_mode_and_legacy_frames(self):
        import struct
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            s=EcologySettings(p/"ecology",p)
            self.assertEqual(struct.unpack("<BBIBBB",s.mode_status()),(1,255,0,0,255,0))
            s.write_mode(bytes([1,1,2,0,0,0,0]))
            with self.assertRaises(ValueError): s.write_mode(bytes([1,1,0,0,0,0,0]))
            with self.assertRaises(ValueError): s.write_mode(bytes([1,1,3,1,0,0,0]))
            s.write(bytes([1,1,2,1,0,0,0,0,0]))
            self.assertEqual(EcologySettings(p/"ecology",p).read_mode(),{"revision":1,"mode":2})
            atomic_json(p/"health.json",{"modeRevision":1,"lifeMode":"pet"})
            self.assertEqual(struct.unpack("<BBIBBB",s.mode_status()),(1,2,1,0,1,1))
            atomic_json(p/"health.json",{"modeRevision":1,"lifeMode":"natural"})
            self.assertEqual(struct.unpack("<BBIBBB",s.mode_status()),(1,2,1,1,2,1))

    def test_balance_policy_revision_and_ack(self):
        import struct
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            s=EcologySettings(p/"ecology",p)
            s.write_balance(bytes([1,1,14,0,0,0,0]))
            with self.assertRaises(ValueError): s.write_balance(bytes([1,1,14,0,0,0,0]))
            with self.assertRaises(ValueError): s.write_balance(bytes([1,1,17,1,0,0,0]))
            atomic_json(p/"health.json",{"balancePolicyRevision":1,"balanceFlags":14})
            self.assertEqual(struct.unpack("<BBIBBB",s.balance_status()),(1,14,1,1,14,1))
            s.write_balance(bytes([1,1,20,1,0,0,0]))
            self.assertEqual(s.read_balance(),{"revision":2,"flags":20})
            atomic_json(p/"health.json",{"balancePolicyRevision":2,"balanceFlags":20})
            self.assertEqual(struct.unpack("<BBIBBB",s.balance_status()),(1,20,2,1,20,1))
