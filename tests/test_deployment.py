import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from deployment.switch_release import switch
from deployment.diagnostics import collect

class DeploymentTests(unittest.TestCase):
    def test_release_switch_rollback(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for name in ("a","b"):
                (root/name/"godot").mkdir(parents=True)
                (root/name/"godot/project.godot").touch()
                (root/name/"deployment").mkdir()
                (root/name/"deployment/supervisor.py").touch()
            pointer=root/"releases"
            with patch("deployment.switch_release.subprocess.run") as smoke:
                smoke.return_value=SimpleNamespace(stdout="",stderr="")
                switch(pointer,root/"world",root/"a")
                switch(pointer,root/"world",root/"b")
                self.assertEqual((pointer/"current").resolve(),root/"b")
                self.assertEqual((pointer/"previous").resolve(),root/"a")
                switch(pointer,root/"world",rollback=True)
                self.assertEqual((pointer/"current").resolve(),root/"a")
                self.assertEqual(smoke.call_count,3)
                smoke.return_value=SimpleNamespace(stdout="",stderr="SCRIPT ERROR")
                with self.assertRaises(ValueError):
                    switch(pointer,root/"world",root/"b")
                self.assertEqual((pointer/"current").resolve(),root/"a")
                smoke.side_effect=RuntimeError("failed smoke")
                with self.assertRaises(RuntimeError):
                    switch(pointer,root/"world",root/"b")
                self.assertEqual((pointer/"current").resolve(),root/"a")
    def test_diagnostics_no_secrets(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.dict(os.environ,{"NEONOCEAN_WORLD_ROOT":temp,"NEONOCEAN_IPC_TOKEN":"secret","NEONOCEAN_PHONE_ADDRESS":"private"}):
                result=collect()
                self.assertGreater(result["diskFreeBytes"],0)
                self.assertNotIn("secret",str(result))
                self.assertNotIn("private",str(result))
