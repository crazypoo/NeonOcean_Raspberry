import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from deployment.switch_release import switch
from deployment.diagnostics import collect
from deployment.supervisor import configure_memory_profile
from deployment.memory_pressure import MemoryPressure

class DeploymentTests(unittest.TestCase):
    def test_low_memory_defaults(self):
        for total in (420000, 950000, 1900000, 2097152):
            env={}
            configure_memory_profile(env, f"MemTotal: {total} kB\n")
            self.assertEqual(env, {"NEONOCEAN_LOW_MEMORY":"1","NEONOCEAN_INTERNAL_SCALE":"0.375" if total<=1048576 else "0.5",
                                   "NEONOCEAN_CACHE_STRIDE":"3" if total<=1048576 else "2",
                                   "NEONOCEAN_DYNAMIC_SCALE":"1","NEONOCEAN_ATLAS":"0"})
        for sample in ("", "MemTotal: bad kB", "MemTotal: 3900000 kB"):
            env={}
            configure_memory_profile(env, sample)
            self.assertEqual(env,{})
        env={"NEONOCEAN_LOW_MEMORY":"0"}
        configure_memory_profile(env,"MemTotal: 1900000 kB")
        self.assertEqual(env,{"NEONOCEAN_LOW_MEMORY":"0"})
        env={"NEONOCEAN_ATLAS":"1","NEONOCEAN_DYNAMIC_SCALE":"0","NEONOCEAN_INTERNAL_SCALE":"0.75"}
        configure_memory_profile(env,"MemTotal: 1900000 kB")
        self.assertEqual(env["NEONOCEAN_ATLAS"],"1")
        self.assertEqual(env["NEONOCEAN_DYNAMIC_SCALE"],"0")
        self.assertEqual(env["NEONOCEAN_INTERNAL_SCALE"],"0.75")

    def test_memory_hysteresis(self):
        m=MemoryPressure()
        def sample(available):
            return m.sample(f"MemTotal: 1000000 kB\nMemAvailable: {available} kB\n")["level"]
        self.assertEqual(sample(100000),1)
        self.assertEqual(sample(40000),2)
        self.assertEqual(m.sample("")["level"],2)
        for _ in range(14):
            self.assertEqual(sample(400000),2)
        self.assertEqual(sample(400000),0)
        self.assertEqual(sample(500000),0)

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
