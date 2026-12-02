import tempfile
import unittest
from pathlib import Path
from services import shared_control as c

SCOPE={"worldId":"legacy","worldEpoch":7}
class SharedControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_SHARED_POLICY":"policy","NEONOCEAN_WORLD_MASTER":str(self.root)}
        self.base={"op":"shared_control_v1",**SCOPE}
    def command(self,extra=None,owner="owner",env=None):
        return c.command(self.root,dict(self.base,**(extra or {})),SCOPE,owner,self.env if env is None else env)
    def test_pause_resume_and_replay(self):
        self.assertTrue(c.allowed(self.root))
        first=self.command()
        self.assertFalse(first["paused"])
        self.assertFalse(first["ecologyWrites"])
        paused=self.command({"paused":True,"revision":0})
        self.assertEqual(paused["revision"],1)
        self.assertFalse(c.allowed(self.root))
        self.assertEqual(c.read(self.root)["revision"],1)
        self.assertEqual((self.root/c.NAME).stat().st_mode&0o777,0o600)
        with self.assertRaises(ValueError): self.command({"paused":False,"revision":0})
        self.assertEqual(self.command({"paused":True,"revision":1}),paused)
        self.assertFalse(self.command({"paused":False,"revision":1})["paused"])
        self.assertTrue(c.allowed(self.root))
    def test_unprovisioned_and_missing_owner(self):
        for env in ({},dict(self.env,NEONOCEAN_SHARED_OBSERVATION="0")):
            with self.assertRaises(ValueError): self.command({"paused":False,"revision":0},env=env)
        with self.assertRaises(ValueError): self.command(owner=None)
        self.assertFalse((self.root/c.NAME).exists())
    def test_wrong_scope_and_malformed_requests(self):
        for extra in ({"worldEpoch":8},{"worldEpoch":True},{"paused":True},{"paused":1,"revision":0},{"paused":True,"revision":False},{"op":"other"}):
            with self.assertRaises(ValueError): self.command(extra)
        self.assertTrue(c.allowed(self.root))
    def test_fail_closed_corruption_and_symlink(self):
        path=self.root/c.NAME
        path.write_text('{"version":1,"paused":false,"paused":true,"revision":0}')
        path.chmod(0o600)
        self.assertFalse(c.allowed(self.root))
        with self.assertRaises(ValueError): self.command({"paused":False,"revision":0})
        path.unlink()
        path.symlink_to(self.root/"missing")
        self.assertFalse(c.allowed(self.root))
    def test_lock_symlink(self):
        (self.root/".shared-control.lock").symlink_to(self.root/"missing")
        with self.assertRaises(OSError): self.command({"paused":True,"revision":0})
        self.assertTrue(c.allowed(self.root))
