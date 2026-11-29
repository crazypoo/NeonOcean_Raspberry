"""Real local installer regression; no systemd or actual user state."""
import fcntl
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

class StableLauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        deployment=root/"deployment"
        deployment.mkdir()
        self.script=deployment/"update_stable_launcher.sh"
        shutil.copyfile(Path(__file__).resolve().parents[1]/"deployment/update_stable_launcher.sh",self.script)
        self.source=deployment/"software_release.py"
        self.source.write_text("API=1\n")
        self.dest=root/"release"
        self.dest.mkdir()
        self.target=self.dest/"bootstrap.py"

    def run_script(self,ok=True):
        result=subprocess.run(["bash",str(self.script)],env=dict(os.environ,NEONOCEAN_RELEASE_ROOT=str(self.dest)),capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode==0,ok,result.stdout+result.stderr)

    def test_install(self):
        self.run_script()
        self.assertEqual(self.target.read_bytes(),self.source.read_bytes())

    def test_upgrade_backup(self):
        self.target.write_text("API=0\n")
        self.run_script()
        self.assertEqual(self.target.read_text(),"API=1\n")
        self.assertEqual(list(self.dest.glob("bootstrap-before-*.py"))[0].read_text(),"API=0\n")

    def test_idempotent(self):
        self.run_script()
        self.run_script()
        self.assertFalse(list(self.dest.glob("bootstrap-before-*.py")))

    def test_running_lock(self):
        self.target.write_text("API=0\n")
        with (self.dest/"bootstrap.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            self.run_script(False)
        self.assertEqual(self.target.read_text(),"API=0\n")

    def test_trial(self):
        self.target.write_text("API=0\n")
        (self.dest/"trial.json").write_text("{}")
        self.run_script(False)
        self.assertEqual(self.target.read_text(),"API=0\n")

    def test_invalid_source(self):
        self.target.write_text("API=0\n")
        self.source.write_text("def !\n")
        self.run_script(False)
        self.assertEqual(self.target.read_text(),"API=0\n")

    def test_symlink(self):
        other=self.dest/"other.py"
        other.write_text("API=0\n")
        self.target.symlink_to(other)
        self.run_script(False)
        self.assertTrue(self.target.is_symlink())
        self.assertEqual(other.read_text(),"API=0\n")

if __name__=="__main__":
    unittest.main()
