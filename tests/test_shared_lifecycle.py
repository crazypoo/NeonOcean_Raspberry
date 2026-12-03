import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from deployment.shared_lifecycle import SharedLifecycle

class SharedLifecycleTests(unittest.TestCase):
    def test_disabled_preserves_independent_lab(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            status=root/"shared-observation-v1.json"
            status.write_text("{}")
            manager=SharedLifecycle({},root,root,root)
            with patch("deployment.shared_lifecycle.subprocess.Popen") as start:
                manager.tick(True);manager.stop()
                start.assert_not_called()
            self.assertTrue(status.exists())

    def test_opt_in_sanitizes_env_and_stops_on_pressure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);now=[0]
            env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_WORLD_MASTER":str(root),
                 "NEONOCEAN_SHARED_POLICY":str(root/"policy"),"NEONOCEAN_IPC_TOKEN":"private",
                 "NEONOCEAN_OTA_PRIVATE_KEY":"private","PATH":"/usr/bin"}
            manager=SharedLifecycle(env,root,root,root,lambda:now[0])
            child=MagicMock();child.pid=321;child.poll.return_value=None
            with patch("deployment.shared_lifecycle.subprocess.Popen",return_value=child) as start, patch("deployment.shared_lifecycle.os.killpg") as kill:
                manager.tick(False);start.assert_not_called()
                manager.tick(True);start.assert_called_once()
                self.assertEqual(start.call_args.kwargs["env"],{"PATH":"/usr/bin"})
                self.assertTrue(start.call_args.kwargs["start_new_session"])
                status=root/"shared-observation-v1.json";status.write_text("{}")
                manager.tick(False);kill.assert_called_once()
                self.assertFalse(status.exists())
                manager.tick(True);self.assertEqual(start.call_count,1)
                now[0]=30;manager.tick(True);self.assertEqual(start.call_count,2)
                manager.stop()

    def test_managed_trial_revokes_running_observation_and_blocks_restart(self):
        import os
        from services import shared_auto,shared_control
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release=root/"release";release.mkdir();now=[0]
            env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_WORLD_MASTER":str(root),
                 "NEONOCEAN_SHARED_POLICY":str(root/"policy"),"NEONOCEAN_MANAGED_RELEASE":"1",
                 "NEONOCEAN_RELEASE_ROOT":str(release),"NEONOCEAN_SHARED_STABLE_RUNTIME":"1",
                 "NEONOCEAN_IPC_TOKEN":"private","NEONOCEAN_SHARED_V2_OBSERVATION":"1"}
            manager=SharedLifecycle(env,root,root,root,lambda:now[0])
            child=MagicMock();child.pid=321;child.poll.return_value=None
            with patch("deployment.shared_lifecycle.subprocess.Popen",return_value=child) as start, patch("deployment.shared_lifecycle.os.killpg") as kill:
                manager.tick()
                start.assert_called_once()
                inherited=start.call_args.kwargs["env"]
                self.assertNotIn("NEONOCEAN_IPC_TOKEN",inherited)
                self.assertTrue(shared_control.managed_runtime_allowed(inherited))
                worker=shared_auto.Auto(root,root/"policy",root,root)
                worker.opening_control=shared_control.read(root)
                policy={"enabled":True}
                with patch.dict(os.environ,inherited,clear=True), patch.object(shared_auto,"read_policy",return_value=(policy,None,None)) as read_policy:
                    self.assertTrue(worker.policy_matches(policy))
                    (release/"trial.json").write_text("{}")
                    self.assertFalse(worker.policy_matches(policy))
                    with patch.object(worker,"close") as close:
                        read_policy.reset_mock()
                        worker.tick()
                        close.assert_called_once()
                        read_policy.assert_not_called()
                status=root/"shared-observation-v1.json";status.write_text("{}")
                now[0]=31;manager.tick()
                kill.assert_called_once()
                self.assertFalse(status.exists())
                self.assertIsNone(manager.child)
                now[0]=62;manager.tick()
                start.assert_called_once()
                (release/"trial.json").unlink()
                manager.tick()
                self.assertEqual(start.call_count,2)
                manager.stop()

    def test_owner_pause_resume_and_corrupt_latch_gate_worker(self):
        from services import shared_control
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);now=[0]
            env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_WORLD_MASTER":str(root),
                 "NEONOCEAN_SHARED_POLICY":str(root/"policy")}
            scope={"worldId":"legacy","worldEpoch":7}
            manager=SharedLifecycle(env,root,root,root,lambda:now[0])
            status=root/"shared-observation-v1.json"
            def change(paused,revision):
                return shared_control.command(root,{"op":"shared_control_v1",**scope,
                    "paused":paused,"revision":revision},scope,"owner",env)
            child=MagicMock();child.pid=321;child.poll.return_value=None
            with patch("deployment.shared_lifecycle.subprocess.Popen",return_value=child) as start, patch("deployment.shared_lifecycle.os.killpg") as kill:
                status.write_text("{}")
                manager.tick()
                start.assert_called_once()
                self.assertFalse(status.exists())
                status.write_text("{}")
                change(True,0)
                manager.tick()
                kill.assert_called_once()
                self.assertFalse(status.exists())
                now[0]=31
                manager.tick()
                self.assertEqual(start.call_count,1)
                change(False,1)
                manager.tick()
                self.assertEqual(start.call_count,2)
                status.write_text("{}")
                (root/shared_control.NAME).write_text("invalid")
                manager.tick()
                self.assertEqual(kill.call_count,2)
                self.assertFalse(status.exists())
                now[0]=100
                manager.tick()
                self.assertEqual(start.call_count,2)

    def test_fast_pause_resume_revokes_previous_worker_and_control_revision(self):
        from services import shared_control
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);now=[0]
            env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_WORLD_MASTER":str(root),
                 "NEONOCEAN_SHARED_POLICY":str(root/"policy")}
            scope={"worldId":"legacy","worldEpoch":7}
            manager=SharedLifecycle(env,root,root,root,lambda:now[0])
            child=MagicMock();child.pid=321;child.poll.return_value=None
            opening=shared_control.read(root)
            def change(paused,revision):
                shared_control.command(root,{"op":"shared_control_v1",**scope,
                    "paused":paused,"revision":revision},scope,"owner",env)
            with patch("deployment.shared_lifecycle.subprocess.Popen",return_value=child) as start, patch("deployment.shared_lifecycle.os.killpg") as kill:
                manager.tick()
                self.assertTrue(shared_control.revision_allowed(root,opening))
                status=root/"shared-observation-v1.json";status.write_text("{}")
                change(True,0);change(False,1)
                self.assertTrue(shared_control.allowed(root))
                self.assertFalse(shared_control.revision_allowed(root,opening))
                manager.tick()
                kill.assert_called_once()
                self.assertFalse(status.exists())
                self.assertEqual(start.call_count,1)
                now[0]=31;manager.tick()
                self.assertEqual(start.call_count,2)
                self.assertEqual(manager.opening_control,shared_control.read(root))

    def test_worker_revision_prevents_stale_phone_status_after_fast_resume(self):
        from services import shared_auto,shared_control,shared_status
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            scope={"worldId":"legacy","worldEpoch":7}
            env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_WORLD_MASTER":str(root),
                 "NEONOCEAN_SHARED_POLICY":"policy"}
            worker=shared_auto.Auto(root,root/"policy",root,root)
            worker.opening_control=shared_control.read(root)
            status={"members":0,"ecologyWrites":False,"controlRevision":0}
            shared_status.publish(root,scope,status,now=100)
            self.assertTrue(shared_status.query(root,scope,now=101,control_revision=0)["available"])
            policy={"enabled":True}
            with patch.object(shared_auto,"read_policy",return_value=(policy,None,None)):
                self.assertTrue(worker.policy_matches(policy))
                for paused,revision in ((True,0),(False,1)):
                    shared_control.command(root,{"op":"shared_control_v1",**scope,"paused":paused,"revision":revision},scope,"owner",env)
                self.assertFalse(worker.policy_matches(policy))
                self.assertFalse(shared_status.query(root,scope,now=101,control_revision=2)["available"])
                # A status with no revision is only acceptable for callers
                # which have not configured the owner-control protocol.
                shared_status.publish(root,scope,{"members":0,"ecologyWrites":False},now=101)
                self.assertFalse(shared_status.query(root,scope,now=102,control_revision=2)["available"])
                self.assertTrue(shared_status.query(root,scope,now=102)["available"])
                worker.opening_control=shared_control.read(root)
                self.assertTrue(worker.policy_matches(policy))
                shared_status.publish(root,scope,{**status,"controlRevision":2},now=102)
                self.assertTrue(shared_status.query(root,scope,now=103,control_revision=2)["available"])

    def test_failed_start_clears_old_status_and_respects_cooldown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);now=[0]
            env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_WORLD_MASTER":str(root),
                 "NEONOCEAN_SHARED_POLICY":str(root/"policy")}
            manager=SharedLifecycle(env,root,root,root,lambda:now[0])
            status=root/"shared-observation-v1.json";status.write_text("{}")
            def fail(*args,**kwargs):
                self.assertFalse(status.exists())
                raise OSError("worker unavailable")
            with patch("deployment.shared_lifecycle.subprocess.Popen",side_effect=fail) as start:
                manager.tick()
                self.assertFalse(status.exists())
                self.assertIsNone(manager.child)
                manager.tick()
                start.assert_called_once()
                now[0]=30
                manager.tick()
                self.assertEqual(start.call_count,2)

    def test_stable_launcher_default_gate_and_explicit_opt_out(self):
        from services import shared_control
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            auth={"kind":"resident_escrow_v2"}
            base={"NEONOCEAN_MANAGED_RELEASE":"1","NEONOCEAN_RELEASE_ROOT":str(root),
                  "NEONOCEAN_SHARED_POLICY":str(root/"policy"),"NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(root/"frame")}
            env=dict(base)
            shared_control.configure_runtime(env,auth)
            self.assertNotIn("NEONOCEAN_SHARED_V2_FRAME",env)
            env["NEONOCEAN_SHARED_STABLE_RUNTIME"]="1"
            self.assertTrue(shared_control.managed_runtime_allowed(env))
            shared_control.configure_runtime(env,auth)
            for key in ("NEONOCEAN_SHARED_OBSERVATION","NEONOCEAN_SHARED_V2_OBSERVATION","NEONOCEAN_SHARED_V2_FRAME"):
                self.assertEqual(env[key],"1")
            disabled={**base,"NEONOCEAN_SHARED_STABLE_RUNTIME":"1","NEONOCEAN_SHARED_V2_FRAME":"0",
                      "NEONOCEAN_SHARED_OBSERVATION":"0","NEONOCEAN_SHARED_V2_OBSERVATION":"0"}
            shared_control.configure_runtime(disabled,auth)
            self.assertEqual(disabled["NEONOCEAN_SHARED_V2_FRAME"],"0")
            self.assertEqual(disabled["NEONOCEAN_SHARED_OBSERVATION"],"0")
            self.assertEqual(disabled["NEONOCEAN_SHARED_V2_OBSERVATION"],"0")
            global_off={**base,"NEONOCEAN_SHARED_STABLE_RUNTIME":"1","NEONOCEAN_SHARED_OBSERVATION":"0",
                        "NEONOCEAN_SHARED_V2_FRAME":"1","NEONOCEAN_SHARED_V2_OBSERVATION":"1"}
            shared_control.configure_runtime(global_off,auth)
            self.assertEqual(global_off["NEONOCEAN_SHARED_V2_FRAME"],"0")
            self.assertEqual(global_off["NEONOCEAN_SHARED_V2_OBSERVATION"],"0")
            unprovisioned={"NEONOCEAN_SHARED_STABLE_RUNTIME":"1"}
            shared_control.configure_runtime(unprovisioned,auth)
            self.assertNotIn("NEONOCEAN_SHARED_V2_FRAME",unprovisioned)
            not_enrolled={**base,"NEONOCEAN_SHARED_STABLE_RUNTIME":"1"}
            shared_control.configure_runtime(not_enrolled,None)
            self.assertNotIn("NEONOCEAN_SHARED_V2_FRAME",not_enrolled)
            (root/"trial.json").write_text("{}")
            trial={**base,"NEONOCEAN_SHARED_STABLE_RUNTIME":"1"}
            self.assertFalse(shared_control.managed_runtime_allowed(trial))
            shared_control.configure_runtime(trial,auth)
            self.assertNotIn("NEONOCEAN_SHARED_V2_FRAME",trial)
            forced={**trial,"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_SHARED_V2_OBSERVATION":"1","NEONOCEAN_SHARED_V2_FRAME":"1"}
            shared_control.configure_runtime(forced,auth)
            for key in ("NEONOCEAN_SHARED_OBSERVATION","NEONOCEAN_SHARED_V2_OBSERVATION","NEONOCEAN_SHARED_V2_FRAME"):
                self.assertEqual(forced[key],"0")

    def test_configured_live_snapshot_pair_defaults_cycle_preserves_opt_out(self):
        from deployment.shared_v2_delivery import config
        from services.shared_independent_release import atomic_private
        from services.shared_transaction import canonical
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/"delivery.json"
            common={"version":2,"network":"192.168.1.0/24","address":"192.168.1.2","port":47832,
                    "peerAddress":"192.168.1.3","peerPort":47832}
            for fields in ({"discoverOfferPath":str(root/"offer.json"),"publishSourceSnapshot":True,"fetchTargetSnapshot":True},
                           {"selectedBundlePath":str(root/"bundle.json"),"fetchSourceSnapshot":True,"publishTargetSnapshot":True}):
                atomic_private(path,canonical({**common,**fields}))
                self.assertTrue(config(path)[0]["cycleOffers"])
                atomic_private(path,canonical({**common,**fields,"cycleOffers":False}))
                self.assertFalse(config(path)[0]["cycleOffers"])



    def test_settled_observation_derived_from_verified_authority_only(self):
        from services import shared_control
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            env={"NEONOCEAN_SHARED_POLICY":str(root/"policy"),
                 "NEONOCEAN_WORLD_MASTER":str(root),"NEONOCEAN_SHARED_V2_FRAME":"1",
                 "NEONOCEAN_SHARED_SETTLED_OBSERVATION":"1"}
            shared_control.configure_runtime(env,None)
            self.assertNotIn("NEONOCEAN_SHARED_SETTLED_OBSERVATION",env)
            for kind in ("birth_independent_release","resource_independent_release"):
                shared_control.configure_runtime(env,{"kind":kind})
                self.assertEqual(env["NEONOCEAN_SHARED_SETTLED_OBSERVATION"],"1")
                self.assertEqual(env["NEONOCEAN_SHARED_V2_FRAME"],"0")
                self.assertEqual(env["NEONOCEAN_SHARED_V2_OBSERVATION"],"0")
                manager=SharedLifecycle(env,root,root,root)
                child=MagicMock();child.pid=321;child.poll.return_value=None
                with patch("deployment.shared_lifecycle.subprocess.Popen",return_value=child) as start, patch("deployment.shared_lifecycle.os.killpg"):
                    manager.tick()
                    self.assertEqual(start.call_args.kwargs["env"]["NEONOCEAN_SHARED_SETTLED_OBSERVATION"],"1")
                    self.assertNotIn("NEONOCEAN_SHARED_V2_FRAME",start.call_args.kwargs["env"])
                    manager.stop()
            env["NEONOCEAN_SHARED_OBSERVATION"]="0"
            shared_control.configure_runtime(env,{"kind":"birth_independent_release"})
            self.assertNotIn("NEONOCEAN_SHARED_SETTLED_OBSERVATION",env)
