import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from deployment.switch_release import switch
from deployment.diagnostics import collect
from deployment.supervisor import configure_memory_profile,DEFAULT_ON_FEATURE_FLAGS
from deployment.memory_pressure import MemoryPressure

class DeploymentTests(unittest.TestCase):
    def test_default_on_flags_exclude_high_risk_lifecycle_actions(self):
        self.assertIn("NEONOCEAN_COGNITION",DEFAULT_ON_FEATURE_FLAGS)
        self.assertIn("NEONOCEAN_BACKGROUND_EXPERIMENT",DEFAULT_ON_FEATURE_FLAGS)
        self.assertIn("NEONOCEAN_UNIVERSE",DEFAULT_ON_FEATURE_FLAGS)
        self.assertIn("NEONOCEAN_MESH",DEFAULT_ON_FEATURE_FLAGS)
        self.assertNotIn("NEONOCEAN_LIVE_WORLD_SWITCH",DEFAULT_ON_FEATURE_FLAGS)
        self.assertNotIn("NEONOCEAN_AUTO_MIGRATION",DEFAULT_ON_FEATURE_FLAGS)
        self.assertNotIn("NEONOCEAN_PHYSICAL_DISPLAY_CONTROL",DEFAULT_ON_FEATURE_FLAGS)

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
                self.assertEqual((pointer/"current").resolve(),(root/"b").resolve())
                self.assertEqual((pointer/"previous").resolve(),(root/"a").resolve())
                switch(pointer,root/"world",rollback=True)
                self.assertEqual((pointer/"current").resolve(),(root/"a").resolve())
                self.assertEqual(smoke.call_count,3)
                smoke.return_value=SimpleNamespace(stdout="",stderr="SCRIPT ERROR")
                with self.assertRaises(ValueError):
                    switch(pointer,root/"world",root/"b")
                self.assertEqual((pointer/"current").resolve(),(root/"a").resolve())
                smoke.side_effect=RuntimeError("failed smoke")
                with self.assertRaises(RuntimeError):
                    switch(pointer,root/"world",root/"b")
                self.assertEqual((pointer/"current").resolve(),(root/"a").resolve())
    def test_cognition_release_preflight(self):
        from deployment.switch_release import cognition_preflight
        import subprocess
        with tempfile.TemporaryDirectory() as temp:
            dest=Path(temp)
            head={"snapshotId":1,"headSnapshotId":1,"data":{"world":{},"ecology":{},"cognition":{"version":2,"rows":{}}}}
            with self.assertRaisesRegex(ValueError,"lacks cognition"):
                cognition_preflight(dest,head)
            (dest/"services").mkdir()
            (dest/"services/cognition_contract.py").touch()
            with patch("deployment.switch_release.subprocess.run") as validate, patch("deployment.switch_release.cognition_renderer_preflight") as renderer:
                cognition_preflight(dest,head)
                self.assertEqual(validate.call_count,1)
                renderer.assert_called_once()
                renderer.side_effect=ValueError("renderer restore failed")
                with self.assertRaisesRegex(ValueError,"renderer restore failed"):
                    cognition_preflight(dest,head)
                self.assertEqual(validate.call_count,2)
                self.assertIn('"version": 2',validate.call_args.kwargs["input"])
                validate.side_effect=subprocess.CalledProcessError(1,["validator"])
                with self.assertRaisesRegex(ValueError,"rejects cognition"):
                    cognition_preflight(dest,head)
                head["headSnapshotId"]=2
                with self.assertRaisesRegex(ValueError,"exact valid head"):
                    cognition_preflight(dest,head)
                self.assertEqual(validate.call_count,3)
                head["headSnapshotId"]=1
                del head["data"]["cognition"]
                cognition_preflight(dest,head)
                self.assertEqual(validate.call_count,3)

    def test_diagnostics_no_secrets(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.dict(os.environ,{"NEONOCEAN_WORLD_ROOT":temp,"NEONOCEAN_IPC_TOKEN":"secret","NEONOCEAN_PHONE_ADDRESS":"private"}):
                result=collect()
                self.assertGreater(result["diskFreeBytes"],0)
                self.assertNotIn("secret",str(result))
                self.assertNotIn("private",str(result))

    def test_hardware_soak_monitor_fails_closed(self):
        from deployment.soak_test import Monitor
        sample=dict(enginePid=10,worldInitialized=True,lifeMode="natural",population=20,fps=29,
                    memoryBytes=1000,memoryLevel=0,savedAt=990,saveErrors=0,droppedSimSeconds=2,
                    thermalLevel=0,temperatureTenths=630,throttled=0,renderer="V3D",
                    healthAgeSeconds=1,timestamp=1000)
        m=Monitor(20,60)
        self.assertEqual(m.check(sample),[])
        self.assertEqual(m.check(dict(sample,timestamp=1010)),[])
        self.assertIn("engine_restarted",m.check(dict(sample,enginePid=11,timestamp=1020)))
        for key,value,reason in (("savedAt",800,"stale_save"),("population",0,"empty_or_invalid_population"),
            ("worldInitialized",False,"uninitialized_world"),("renderer","llvmpipe","software_or_unknown_renderer"),
            ("throttled",1,"active_power_or_thermal_limit"),("temperatureTenths",-32768,"critical_or_unknown_temperature"),
            ("fps",float("nan"),"invalid_fps")):
            self.assertIn(reason,Monitor(20,60).check(dict(sample,**{key:value})))
        self.assertIn("missing_heartbeat",m.check({}))
        self.assertIn("simulation_drop_budget_exceeded",m.check(dict(sample,timestamp=1030,droppedSimSeconds=63)))

    def test_acceptance_rejects_short_or_wrong_hardware_log(self):
        import json
        from deployment.acceptance import hardware,ci
        commit="a"*40
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.jsonl"
            header=dict(schemaVersion=2,buildCommit=commit,board="Pi4",requestedHours=72,
                        intervalSeconds=10,minFPS=20,maxDroppedSeconds=60)
            path.write_text(json.dumps(header)+"\n"+json.dumps(dict(summary=True,passed=True,durationQualified=True,samples=1,failedSamples=0,elapsedSeconds=259200))+"\n")
            with self.assertRaises(ValueError): hardware(path,commit,"Pi4")
            with self.assertRaises(ValueError): hardware(path,"b"*40,"Pi4")
        with patch("deployment.acceptance.subprocess.check_output") as api:
            api.return_value=json.dumps({"workflow_runs":[dict(id=1,name="test",head_sha=commit,status="completed",conclusion="success")]})
            self.assertEqual(ci("owner/repo",commit,{"test"}),{"test":1})
            with self.assertRaises(ValueError): ci("owner/repo","b"*40,{"test"})
            api.return_value=json.dumps({"workflow_runs":[dict(id=1,name="test",head_sha=commit,status="completed",conclusion="success"),dict(id=2,name="test",head_sha=commit,status="completed",conclusion="failure")]})
            with self.assertRaises(ValueError): ci("owner/repo",commit,{"test"})
