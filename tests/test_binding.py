import tempfile
import unittest
from services.binding import Binding, identity

OWNER="public:AA:BB:CC:DD:EE:01"
MEMBER="random:AA:BB:CC:DD:EE:02"

class BindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now=100.0
        self.binding=Binding(self.tmp.name,lambda:self.now)
        self.addCleanup(lambda:self.binding.db.close())

    def enroll(self,key,path="/peer"):
        self.assertTrue(self.binding.open())
        self.assertTrue(self.binding.display(path,123))
        return self.binding.claim(path,key)

    def test_default_discovery_and_stable_identity(self):
        b=self.binding
        self.assertTrue(b.active())
        data=b.info()
        self.assertEqual(len(data),20)
        self.assertEqual(data[:4],bytes([1,1,0,4]))
        self.assertEqual(data[4:],b.device_id.bytes)
        self.assertEqual(self.enroll(OWNER),(1,2))
        old=b.device_id
        b.db.close()
        self.binding=Binding(self.tmp.name,lambda:self.now)
        self.assertEqual(self.binding.device_id,old)
        self.assertEqual(self.binding.role(OWNER),(1,2))
        self.assertFalse(self.binding.active())
        self.assertEqual(self.binding.claim("/new_path",OWNER),(1,2))

    def test_unbound_and_wrong_candidate_rejected(self):
        b=self.binding
        self.assertFalse(b.allowed(OWNER,"control"))
        with self.assertRaises(ValueError):
            b.claim("/peer",OWNER)
        self.assertTrue(b.display("/peer",42))
        self.assertEqual(b.screen()["code"],"000042")
        self.assertFalse(b.display("/other",42))
        with self.assertRaises(ValueError):
            b.claim("/other",MEMBER)
        self.assertTrue(b.open())
        self.assertEqual(b.screen()["code"],"000042")
        self.assertEqual(b.claim("/peer",OWNER),(1,2))
        self.assertIsNone(b.screen()["code"])

    def test_timeout_and_attempt_limit(self):
        b=self.binding
        self.assertTrue(b.display("/peer",123456))
        self.now+=121
        with self.assertRaises(ValueError):
            b.claim("/peer",OWNER)
        self.assertEqual(b.expire(),"/peer")
        self.assertTrue(b.open())
        for _ in range(5):
            self.assertTrue(b.display("/peer",123456))
            b.cancel("/peer")
        self.assertFalse(b.display("/peer",123456))
        self.assertFalse(b.open())
        self.now+=301
        self.assertTrue(b.open())

    def test_roles_capacity_and_transfer(self):
        b=self.binding
        self.enroll(OWNER)
        self.enroll(MEMBER)
        self.enroll("public:AA:BB:CC:DD:EE:03")
        self.enroll("public:AA:BB:CC:DD:EE:04")
        self.assertFalse(b.open())
        self.assertEqual(b.members(OWNER),bytes([1,2,1,1,1]))
        self.assertTrue(b.allowed(MEMBER,"control"))
        self.assertTrue(b.allowed(MEMBER,"device_control"))
        self.assertFalse(b.allowed(MEMBER,"scene_control"))
        self.assertFalse(b.allowed(MEMBER,"ota_data"))
        self.assertTrue(b.allowed(OWNER,"ota_data"))
        with self.assertRaises(ValueError):
            b.members(MEMBER)
        with self.assertRaises(ValueError):
            b.remove(MEMBER,3)
        with self.assertRaises(ValueError):
            b.remove(OWNER,1)
        self.assertEqual(b.remove(MEMBER,2),MEMBER)
        self.assertFalse(b.allowed(MEMBER,"control"))
        with self.assertRaises(ValueError):
            b.claim("/peer",MEMBER)
        self.assertEqual(len(b.reset()),3)
        self.assertEqual(b.phones(),[])
        self.assertEqual(self.enroll(MEMBER),(1,2))

    def test_family_policy_persists_and_is_owner_only(self):
        b=self.binding
        self.enroll(OWNER)
        self.enroll(MEMBER)
        self.assertEqual(b.family(OWNER),bytes([1,3,2,0,0]))
        self.assertEqual(b.family(MEMBER),bytes([1,0,2,0,0]))
        with self.assertRaises(ValueError):
            b.set_family(MEMBER,2,0)
        with self.assertRaises(ValueError):
            b.set_family(OWNER,1,0)
        b.set_family(OWNER,2,0)
        self.assertFalse(b.allowed(MEMBER,"control"))
        self.assertFalse(b.allowed(MEMBER,"stream"))
        self.assertTrue(b.allowed(MEMBER,"device_control"))
        self.assertFalse(b.allowed(MEMBER,"ota_control"))
        b.db.close()
        self.binding=Binding(self.tmp.name,lambda:self.now)
        self.assertFalse(self.binding.feeding_allowed(MEMBER))
        self.binding.remove(OWNER,2)
        self.enroll(MEMBER)
        self.assertTrue(self.binding.feeding_allowed(MEMBER))

    def test_bond_identity(self):
        info={"Address":"aa:bb:cc:dd:ee:02","AddressType":"random","Connected":True,"Paired":True,"Bonded":True}
        self.assertEqual(identity(info),MEMBER)
        for field in ("Connected","Paired","Bonded"):
            with self.assertRaises(ValueError):
                identity(dict(info,**{field:False}))
        with self.assertRaises(ValueError):
            identity(dict(info,AddressType="unknown"))
