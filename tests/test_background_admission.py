import json
import os
import tempfile
import unittest
from pathlib import Path
from deployment.background_admission import background_enabled,effective_rows,locked_world
from services.neonpack import atomic_json

class BackgroundAdmissionTests(unittest.TestCase):
    def test_default_on_exclusions(self):
        self.assertTrue(background_enabled({}))
        env={"NEONOCEAN_BACKGROUND_EXPERIMENT":"1"}
        self.assertTrue(background_enabled(env))
        self.assertFalse(background_enabled({"NEONOCEAN_BACKGROUND_EXPERIMENT":"0"}))
        for key in ("NEONOCEAN_MANAGED_RELEASE","NEONOCEAN_AUTO_MIGRATION","NEONOCEAN_LIVE_MIGRATION","NEONOCEAN_ASYNC_SIM","NEONOCEAN_SHARED","NEONOCEAN_RELEASE_ROOT"):
            self.assertFalse(background_enabled(dict(env,**{key:"1"})))
    def test_session_epoch_fence_and_stale(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"background-health.json"
            atomic_json(p,{"version":1,"session":"a","active":"legacy","revision":3,"rows":[{"id":"other","state":"background","completedTicks":10}]})
            now=p.stat().st_mtime
            self.assertEqual(effective_rows(root,"a","legacy",3,now)["other"]["completedTicks"],10)
            for session,active,revision,stamp in (("b","legacy",3,now),("a","other",3,now),("a","legacy",4,now),("a","legacy",3,now+9)):
                self.assertEqual(effective_rows(root,session,active,revision,stamp),{})
    def test_world_lock_fence(self):
        import fcntl
        with tempfile.TemporaryDirectory() as root:
            self.assertFalse(locked_world(root))
            with (Path(root)/"engine.lock").open("a") as handle:
                fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
                self.assertTrue(locked_world(root))
            self.assertFalse(locked_world(root))

class BackgroundCloseTests(unittest.TestCase):
    def test_close_receipt_fenced(self):
        from deployment.background_admission import valid_close
        receipt={"version":1,"session":"s","active":"legacy","ok":True,"rows":[{"id":"a","state":"saved","completedTicks":12,"savedAt":123.0,"snapshotId":6}]}
        self.assertTrue(valid_close(receipt,"s","legacy",{"a"}))
        self.assertFalse(valid_close(receipt,"old","legacy",{"a"}))
        self.assertFalse(valid_close(receipt,"s","legacy",{"a","b"}))
        self.assertFalse(valid_close(dict(receipt,ok=False),"s","legacy",{"a"}))
        self.assertFalse(valid_close(dict(receipt,rows=[dict(receipt["rows"][0],savedAt=float("nan"))]),"s","legacy",{"a"}))
        self.assertTrue(valid_close(dict(receipt,rows=[{"id":"a","state":"untouched"}]),"s","legacy",{"a"}))

    def test_durable_head_not_post_commit_clock(self):
        from deployment.background_admission import BackgroundAdmission
        class Worlds:
            def snapshot(self,key):
                return {"snapshotId":6,"headSnapshotId":6,"savedAt":100.0}
        with tempfile.TemporaryDirectory() as root:
            admission=BackgroundAdmission(Worlds(),"legacy",{},root)
            admission.roots={"a":{}}
            admission.opening={"a":5}
            atomic_json(Path(root)/"background-close.json",{"version":1,"session":admission.session,"active":"legacy","ok":True,"rows":[{"id":"a","state":"saved","completedTicks":12,"savedAt":101.0,"snapshotId":6}]})
            self.assertTrue(admission.verify_closed())
            admission.opening["a"]=6
            self.assertFalse(admission.verify_closed())

    def test_late_admission_holds_single_lock(self):
        from contextlib import nullcontext
        from unittest.mock import patch
        from deployment.background_admission import BackgroundAdmission
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            class Worlds:
                def __init__(self):
                    self.root=root
                    self.state={"active":"legacy","revision":1,"pending":None,"worlds":{"legacy":{},"a":{"backgroundPolicy":"sleep"},"b":{"backgroundPolicy":"sleep"}}}
                def locked(self): return nullcontext()
                def read(self): return self.state
                def world_root(self,key): return root/key
                def snapshot(self,key): return {"snapshotId":5,"headSnapshotId":5}
            worlds=Worlds()
            for key in ("a","b"):
                (root/key).mkdir()
                (root/key/"world.sqlite3").touch()
            env={"NEONOCEAN_BACKGROUND_EXPERIMENT":"1","NEONOCEAN_OTA_ROOT":str(root/"ota")}
            admission=BackgroundAdmission(worlds,"legacy",env,root)
            self.addCleanup(admission.close)
            with patch("deployment.background_admission.read_meminfo",return_value={"MemAvailable":1024*1024}),patch("deployment.background_admission.shutil.disk_usage") as disk:
                disk.return_value.free=1024*1024*1024
                admission.acquire()
                self.assertEqual(env["NEONOCEAN_BACKGROUND_SESSION"],admission.session)
                self.assertEqual(admission.roots,{})
                worlds.state["worlds"]["a"]["backgroundPolicy"]="continue"
                worlds.state["revision"]+=1
                admission.publish()
                self.assertEqual(set(admission.roots),{"a"})
                self.assertTrue(locked_world(root/"a"))
                worlds.state["worlds"]["b"]["backgroundPolicy"]="continue"
                admission.publish()
                self.assertEqual(set(admission.roots),{"a"})

    def test_reject_active_and_unknown_status_in_background_health(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"background-health.json"
            base={"version":1,"session":"a","active":"legacy","revision":3}
            for row in ({"id":"legacy","state":"background"},{"id":"other","state":"limited","reason":"unknown"}):
                atomic_json(p,dict(base,rows=[row]))
                self.assertEqual(effective_rows(root,"a","legacy",3,p.stat().st_mtime),{})
            atomic_json(p,dict(base,rows=[{"id":"other","state":"limited","reason":"device_budget","retiring":True}]))
            self.assertTrue(effective_rows(root,"a","legacy",3,p.stat().st_mtime)["other"]["retiring"])

    def test_auto_repair_requires_explicit_experimental_opt_in(self):
        from unittest.mock import patch
        from deployment.background_admission import BackgroundAdmission
        with tempfile.TemporaryDirectory() as root:
            admission=BackgroundAdmission(object(),"legacy",{"NEONOCEAN_BACKGROUND_EXPERIMENT":"1"},root)
            with patch("deployment.background_admission.WorldStore") as store:
                self.assertEqual(admission._exact_repair("b",Path(root)),{})
                store.assert_not_called()
                admission.env["NEONOCEAN_BACKGROUND_AUTO_REPAIR"]="1"
                admission.repair_attempts.add("b")
                self.assertEqual(admission._exact_repair("b",Path(root)),{})
                store.assert_not_called()
