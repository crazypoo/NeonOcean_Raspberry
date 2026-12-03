import hashlib
import os
import sqlite3
import struct
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from deployment import software_release as r
from services.software_ota import SoftwareOTA
from services.binding import Binding

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Isolate legacy policy paths; never touch a developer's real home.
        env=patch.dict(os.environ,{"XDG_DATA_HOME":str(Path(self.tmp.name)/"data"),
            "NEONOCEAN_SCENE_ROOT":str(Path(self.tmp.name)/"scenes"),
            "NEONOCEAN_ECOLOGY_ROOT":str(Path(self.tmp.name)/"ecology")})
        env.start()
        self.addCleanup(env.stop)
        self.root=Path(self.tmp.name)/"release"
        self.root.mkdir()
        self.world=Path(self.tmp.name)/"world"
        self.world.mkdir()
        self.key=Path(self.tmp.name)/"key.pem"
        self.pub=Path(self.tmp.name)/"pub.pem"
        subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(self.key)],check=True,capture_output=True)
        subprocess.run(["openssl","pkey","-in",str(self.key),"-pubout","-out",str(self.pub)],check=True,capture_output=True)
        self.old=Path(self.tmp.name)/"old"
        self.old.mkdir()
        r.point(self.root/"current",self.old)
        self.bundle=self.root/"candidate.zip"
        with sqlite3.connect(self.world/"world.sqlite3") as db:
            db.execute("CREATE TABLE fish(id INTEGER)")
            db.execute("INSERT INTO fish VALUES(7)")

    def make_bundle(self,build=1,extra=None,tamper=False):
        files={name:b"test file" for name in r.REQUIRED}
        if extra: files.update(extra)
        manifest={"format":1,"build":build,"version":"1.0.0","architecture":"any","launcherAPI":1,"worldSchema":2,"files":{k:hashlib.sha256(v).hexdigest() for k,v in files.items()}}
        raw=r.canonical(manifest)
        msg=Path(self.tmp.name)/"msg"
        sig=Path(self.tmp.name)/"sig"
        msg.write_bytes(raw)
        subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(self.key),"-rawin","-in",str(msg),"-out",str(sig)],check=True,capture_output=True)
        with zipfile.ZipFile(self.bundle,"w") as z:
            z.writestr("manifest.json",raw)
            z.writestr("signature.bin",sig.read_bytes())
            for name,data in files.items():
                z.writestr(name,data+b"tampered" if tamper and name=="godot/project.godot" else data)

    def queue(self,build=1):
        self.make_bundle(build)
        r.state(self.root,phase=r.QUEUED,candidate=build)

    def test_signed_manifest_and_path_guards(self):
        self.make_bundle()
        self.assertEqual(r.verify_bundle(self.bundle,self.pub)["build"],1)
        with self.assertRaises(ValueError): r.verify_bundle(self.bundle,self.pub,1)
        self.make_bundle(tamper=True)
        with self.assertRaises(ValueError): r.verify_bundle(self.bundle,self.pub)
        self.make_bundle(extra={"godot/../evil":b"bad"})
        with self.assertRaises(ValueError): r.verify_bundle(self.bundle,self.pub)
        self.make_bundle(extra={"services/.hidden":b"bad"})
        with self.assertRaises(ValueError): r.verify_bundle(self.bundle,self.pub)

    def test_shared_external_fence_rejects_ota_before_candidate_work(self):
        self.queue()
        path=r.shared_external_fence(self.world)
        path.parent.mkdir(mode=0o700)
        with patch.object(r,"verify_bundle") as verify,patch.object(r,"smoke") as smoke:
            with self.assertRaisesRegex(ValueError,"retained external quarantine"):
                r.activate(self.root,self.world,self.pub,dict(os.environ))
            verify.assert_not_called()
            smoke.assert_not_called()
        self.assertEqual((self.root/"current").resolve(),self.old)
        self.assertFalse((self.root/"trial.json").exists())
        self.assertEqual(r.read(self.root/"software-state.json")["phase"],r.QUEUED)
        with sqlite3.connect(self.world/"world.sqlite3") as db:
            self.assertEqual(db.execute("SELECT id FROM fish").fetchall(),[(7,)])

    def test_failed_smoke_does_not_switch(self):
        self.queue()
        with patch.object(r,"smoke",side_effect=ValueError("bad smoke")):
            with self.assertRaises(ValueError): r.activate(self.root,self.world,self.pub,dict(os.environ))
        self.assertEqual((self.root/"current").resolve(),self.old)
        self.assertFalse((self.root/"trial.json").exists())

    def test_trial_refuses_missing_or_regressed_ecology_snapshot(self):
        import json
        from deployment.supervisor import trial_snapshot_ready
        uid="legacy"
        backups=self.root/"trial-worlds"
        backups.mkdir()
        raw=json.dumps({"life":{"clock":10,"mode":"natural"}}).encode()
        with sqlite3.connect(backups/"legacy.sqlite3") as db:
            db.execute("CREATE TABLE snapshots(id INTEGER,payload BLOB,digest TEXT)")
            db.execute("INSERT INTO snapshots VALUES(?,?,?)",(7,raw,hashlib.sha256(raw).hexdigest()))
        r.atomic(self.root/"trial.json",{"worldId":uid,"worldBackups":{uid:{"existed":True}}})
        self.assertFalse(trial_snapshot_ready(self.world,self.root,{"worldInitialized":False},100,uid))
        sample={"worldInitialized":True,"saveErrors":0,"lifeMode":"natural"}
        current={"snapshotId":8,"headSnapshotId":8,"savedAt":101,"data":{"life":{"clock":11,"mode":"natural"},"balance":{"stocks":{"forage":1}}}}
        with patch("services.world_store.WorldStore") as store:
            store.return_value.load.return_value=current
            self.assertTrue(trial_snapshot_ready(self.world,self.root,sample,100,uid))
            current["data"]["life"]["clock"]=9
            self.assertFalse(trial_snapshot_ready(self.world,self.root,sample,100,uid))
            current["data"]["life"]["clock"]=11
            current["headSnapshotId"]=9
            self.assertFalse(trial_snapshot_ready(self.world,self.root,sample,100,uid))
            current["headSnapshotId"]=8
            current["data"]["life"]["mode"]="pet"
            sample["lifeMode"]="pet"
            self.assertFalse(trial_snapshot_ready(self.world,self.root,sample,100,uid))

    def test_trial_empty_heartbeat_cannot_hide_durable_snapshot(self):
        from deployment.supervisor import trial_snapshot_ready
        uid="legacy"
        r.atomic(self.root/"trial.json",{"worldId":uid,"worldBackups":{uid:{"existed":False}}})
        world=self.world/"empty-trial"
        world.mkdir()
        sample={"worldInitialized":False,"saveErrors":0}
        self.assertTrue(trial_snapshot_ready(world,self.root,sample,100,uid))
        with sqlite3.connect(world/"world.sqlite3") as db:
            db.execute("CREATE TABLE snapshots(id INTEGER)")
        self.assertTrue(trial_snapshot_ready(world,self.root,sample,100,uid))
        with sqlite3.connect(world/"world.sqlite3") as db:
            db.execute("INSERT INTO snapshots VALUES(1)")
        self.assertFalse(trial_snapshot_ready(world,self.root,sample,100,uid))

    def test_trial_power_loss_rollback_restores_world(self):
        self.queue()
        with patch.object(r,"smoke"):
            j=r.activate(self.root,self.world,self.pub,dict(os.environ))
        self.assertEqual((self.root/"current").resolve(),Path(j["new"]))
        with sqlite3.connect(self.world/"world.sqlite3") as db:
            db.execute("UPDATE fish SET id=99")
        r.recover(self.root,self.world)
        self.assertEqual((self.root/"current").resolve(),self.old)
        with sqlite3.connect(self.world/"world.sqlite3") as db:
            self.assertEqual(db.execute("SELECT id FROM fish").fetchone()[0],7)
        self.assertEqual(r.read(self.root/"software-state.json")["phase"],r.ROLLED_BACK)
        self.assertEqual(r.read(self.root/"software-state.json")["highest"],1)

    def test_active_nonlegacy_world_rollback(self):
        import uuid
        uid=str(uuid.uuid4())
        target=self.world/"instances"/uid/"world"
        target.mkdir(parents=True)
        with sqlite3.connect(target/"world.sqlite3") as db:
            db.execute("CREATE TABLE fish(id INTEGER)")
            db.execute("INSERT INTO fish VALUES(42)")
        r.atomic(self.world/"worlds-v1.json",{"schemaVersion":1,"revision":3,"active":uid,"worlds":{"legacy":{} ,uid:{}}, "pending":None,"last":None})
        self.queue()
        with patch.object(r,"smoke"):
            j=r.activate(self.root,self.world,self.pub,dict(os.environ))
        self.assertEqual(j["worldId"],uid)
        self.assertEqual(set(j["worldBackups"]),{"legacy",uid})
        with sqlite3.connect(target/"world.sqlite3") as db: db.execute("UPDATE fish SET id=99")
        with sqlite3.connect(self.world/"world.sqlite3") as db: db.execute("UPDATE fish SET id=88")
        r.recover(self.root,self.world)
        with sqlite3.connect(target/"world.sqlite3") as db: self.assertEqual(db.execute("SELECT id FROM fish").fetchone()[0],42)
        with sqlite3.connect(self.world/"world.sqlite3") as db: self.assertEqual(db.execute("SELECT id FROM fish").fetchone()[0],7)

    def test_habitat_policy_and_acclimation_survive_all_world_rollback(self):
        import uuid
        from services.world_store import WorldStore
        from test_world_store import sample
        uid=str(uuid.uuid4())
        target=self.world/"instances"/uid/"world"
        target.mkdir(parents=True)
        expected={}
        for name,root,policy,offset in (("legacy",self.world,"free",0.25),(uid,target,"fantasy",-0.75)):
            data=sample()
            data["world"]["habitat_policy"]=policy
            data["world"]["creatures"][0]["thermal_acclimation"]=offset
            store=WorldStore(root)
            try: store.save(data)
            finally: store.close()
            expected[name]=data["world"]
        r.atomic(self.world/"worlds-v1.json",{"schemaVersion":1,"revision":3,"active":uid,"worlds":{"legacy":{},uid:{}},"pending":None,"last":None})
        self.queue()
        with patch.object(r,"smoke"):
            journal=r.activate(self.root,self.world,self.pub,dict(os.environ))
        self.assertEqual(set(journal["worldBackups"]),{"legacy",uid})
        for root in (self.world,target):
            store=WorldStore(root)
            try: store.save(sample(10))
            finally: store.close()
        r.recover(self.root,self.world)
        for name,root in (("legacy",self.world),(uid,target)):
            store=WorldStore(root,readonly=True)
            try: self.assertEqual(store.load()["data"]["world"],expected[name])
            finally: store.close()

    def test_cognition_renderer_preflight_isolated_and_fail_closed(self):
        import json
        from types import SimpleNamespace
        dest=self.root/"candidate-probe"
        (dest/"godot/core").mkdir(parents=True)
        raw=b'{"cognition":{"version":2,"rows":{}}}'
        with self.assertRaisesRegex(ValueError,"lacks cognition renderer"):
            r.cognition_renderer_preflight(dest,raw,dict(os.environ))
        (dest/"godot/core/ota_cognition_preflight.gd").touch()
        def run(args,**kwargs):
            self.assertEqual(args[0],"fake-godot")
            self.assertEqual(Path(args[-1]).read_bytes(),raw)
            self.assertNotIn("NEONOCEAN_WORLD_ROOT",kwargs["env"])
            self.assertNotIn("NEONOCEAN_RUNTIME_DIR",kwargs["env"])
            self.assertNotEqual(kwargs["env"]["HOME"],str(Path.home()))
            self.assertEqual(kwargs["timeout"],60)
            return SimpleNamespace(stdout="COGNITION OTA restore: PASS\n",stderr="")
        env={**os.environ,"GODOT_BIN":"fake-godot","NEONOCEAN_WORLD_ROOT":str(self.world),"NEONOCEAN_RUNTIME_DIR":"secret"}
        with patch.object(r.subprocess,"run",side_effect=run):
            r.cognition_renderer_preflight(dest,raw,env)
        for result in (SimpleNamespace(stdout="",stderr=""),SimpleNamespace(stdout="COGNITION OTA restore: PASS\n",stderr="ERROR: corruption")):
            with patch.object(r.subprocess,"run",return_value=result):
                with self.assertRaisesRegex(ValueError,"renderer restore failed"):
                    r.cognition_renderer_preflight(dest,raw,env)
        with patch.object(r.subprocess,"run",side_effect=subprocess.TimeoutExpired("godot",60)):
            with self.assertRaisesRegex(ValueError,"renderer restore failed"):
                r.cognition_renderer_preflight(dest,raw,env)
        failure=subprocess.CalledProcessError(1,["godot"],output="engine startup",stderr="ERROR: COGNITION OTA restore: exact v2 field differs: strength")
        with patch.object(r.subprocess,"run",side_effect=failure):
            with self.assertRaisesRegex(ValueError,"renderer restore failed") as normal:
                r.cognition_renderer_preflight(dest,raw,env)
            self.assertFalse(getattr(normal.exception,"__notes__",[]))
            with self.assertRaisesRegex(ValueError,"renderer restore failed") as diagnostic:
                r.cognition_renderer_preflight(dest,raw,{**env,"NEONOCEAN_COGNITION_RESTORE_DIAGNOSTICS":"1"})
            self.assertIn("exact v2 field differs: strength"," ".join(diagnostic.exception.__notes__))

    def test_cognition_trial_preflight_and_all_world_rollback(self):
        import uuid, json
        from services.world_store import WorldStore
        from test_world_store import sample
        uid=str(uuid.uuid4())
        target=self.world/"instances"/uid/"world"
        target.mkdir(parents=True)
        expected={}
        for name,root,kind,strength in (("legacy",self.world,"danger",0.8123456789012345),(uid,target,"food",0.2123456789012345)):
            data=sample()
            resident=data["world"]["creatures"][0]["uuid"]
            data["cognition"]={"version":2,"clock":struct.pack("<d",0.0).hex(),"rows":{
                resident:{kind+":4":{"kind":kind,"region":4,"at":struct.pack("<d",0.0).hex(),
                                    "tick":"0","count":1,"strength":struct.pack("<d",strength).hex()}}}}
            with_store=WorldStore(root)
            try: with_store.save(data)
            finally: with_store.close()
            expected[name]=data["cognition"]
        r.atomic(self.world/"worlds-v1.json",{"schemaVersion":1,"revision":3,"active":uid,"worlds":{"legacy":{},uid:{}},"pending":None,"last":None})
        self.queue()
        with patch.object(r,"smoke"):
            with self.assertRaisesRegex(ValueError,"lacks cognition"):
                r.activate(self.root,self.world,self.pub,dict(os.environ))
        self.assertEqual((self.root/"current").resolve(),self.old)
        self.assertFalse((self.root/"trial.json").exists())
        # Use the actual target wire validator from the source checkout.
        contract=Path(r.__file__).resolve().parents[1]/"services/cognition_contract.py"
        self.make_bundle(extra={"services/cognition_contract.py":contract.read_bytes()})
        r.state(self.root,phase=r.QUEUED,candidate=1)
        # A wire-compatible candidate is still rejected if the renderer
        # refuses the exact archived/active snapshot. Unit mock is not
        # evidence of a real Godot pass.
        with patch.object(r,"smoke"), patch.object(r,"cognition_renderer_preflight",side_effect=ValueError("candidate cognition renderer restore failed")):
            with self.assertRaisesRegex(ValueError,"renderer restore failed"):
                r.activate(self.root,self.world,self.pub,dict(os.environ))
        self.assertEqual((self.root/"current").resolve(),self.old)
        self.assertFalse((self.root/"trial.json").exists())
        r.state(self.root,phase=r.QUEUED,candidate=1)
        with patch.object(r,"smoke"), patch.object(r,"cognition_renderer_preflight") as probe:
            journal=r.activate(self.root,self.world,self.pub,dict(os.environ))
            self.assertEqual(probe.call_count,2)
            self.assertEqual({json.loads(call.args[1])["cognition"]["rows"][resident].get("food:4",{}).get("strength","") for call in probe.call_args_list},{"",struct.pack("<d",0.2123456789012345).hex()})
        self.assertEqual(set(journal["worldBackups"]),{"legacy",uid})
        for root in (self.world,target):
            store=WorldStore(root)
            try: store.save(sample(10))
            finally: store.close()
        r.recover(self.root,self.world)
        self.assertEqual((self.root/"current").resolve(),self.old)
        for name,root in (("legacy",self.world),(uid,target)):
            store=WorldStore(root,readonly=True)
            try: self.assertEqual(store.load()["data"]["cognition"],expected[name])
            finally: store.close()

    def test_corrupt_backup_prevents_any_restore(self):
        import uuid
        uid=str(uuid.uuid4())
        target=self.world/"instances"/uid/"world"
        target.mkdir(parents=True)
        with sqlite3.connect(target/"world.sqlite3") as db:
            db.execute("CREATE TABLE fish(id INTEGER)")
            db.execute("INSERT INTO fish VALUES(42)")
        r.atomic(self.world/"worlds-v1.json",{"schemaVersion":1,"revision":3,"active":uid,"worlds":{"legacy":{},uid:{}},"pending":None,"last":None})
        self.queue()
        with patch.object(r,"smoke"):
            j=r.activate(self.root,self.world,self.pub,dict(os.environ))
        with sqlite3.connect(self.world/"world.sqlite3") as db: db.execute("UPDATE fish SET id=88")
        backup=self.root/"trial-worlds"/(uid+".sqlite3")
        valid=backup.read_bytes()
        backup.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError,"digest"):
            r.recover(self.root,self.world)
        with sqlite3.connect(self.world/"world.sqlite3") as db: self.assertEqual(db.execute("SELECT id FROM fish").fetchone()[0],88)
        self.assertTrue((self.root/"trial.json").exists())
        backup.write_bytes(valid)
        r.recover(self.root,self.world)
        with sqlite3.connect(self.world/"world.sqlite3") as db: self.assertEqual(db.execute("SELECT id FROM fish").fetchone()[0],7)

    def test_trial_restores_policy_and_bootstrap_files(self):
        import uuid
        uid=str(uuid.uuid4())
        target=self.world/"instances"/uid/"world"
        target.mkdir(parents=True)
        with sqlite3.connect(target/"world.sqlite3") as db:
            db.execute("CREATE TABLE fish(id INTEGER)")
            db.execute("INSERT INTO fish VALUES(42)")
        r.atomic(self.world/"worlds-v1.json",{"schemaVersion":1,"revision":3,"active":"legacy","worlds":{"legacy":{}},"archived":{uid:{}},"pending":None,"last":None})
        policy=Path(os.environ["NEONOCEAN_ECOLOGY_ROOT"])/"mode.json"
        policy.parent.mkdir(parents=True)
        policy.write_text('{"mode":"pet"}')
        archived_policy=target.parent/"ecology"/"lifetime.json"
        archived_policy.parent.mkdir()
        archived_policy.write_text('{"timeScale":1}')
        request=target/"bootstrap-request.json"
        request.write_text('{"old":true}')
        self.queue()
        with patch.object(r,"smoke"):
            j=r.activate(self.root,self.world,self.pub,dict(os.environ))
        self.assertEqual(set(j["worldBackups"]),{"legacy",uid})
        self.assertIn(uid+"/lifetime.json",j["configBackups"])
        policy.write_text('{"mode":"natural"}')
        archived_policy.unlink()
        request.write_text('{"new":true}')
        added=target.parent/"ecology"/"combat.json"
        added.write_text("{}")
        with sqlite3.connect(self.world/"world.sqlite3") as db: db.execute("UPDATE fish SET id=99")
        backup=self.root/"trial-configs"/(uid+"/lifetime.json")
        valid=backup.read_bytes()
        backup.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError,"config digest"):
            r.recover(self.root,self.world)
        with sqlite3.connect(self.world/"world.sqlite3") as db: self.assertEqual(db.execute("SELECT id FROM fish").fetchone()[0],99)
        self.assertEqual(policy.read_text(),'{"mode":"natural"}')
        backup.write_bytes(valid)
        r.recover(self.root,self.world)
        self.assertEqual(policy.read_text(),'{"mode":"pet"}')
        self.assertEqual(archived_policy.read_text(),'{"timeScale":1}')
        self.assertEqual(request.read_text(),'{"old":true}')
        self.assertFalse(added.exists())
        with sqlite3.connect(self.world/"world.sqlite3") as db: self.assertEqual(db.execute("SELECT id FROM fish").fetchone()[0],7)

    def test_pending_world_transition_blocks_software_trial(self):
        r.atomic(self.world/"worlds-v1.json",{"schemaVersion":1,"revision":1,"active":"legacy","worlds":{"legacy":{}},"pending":{},"last":{"state":"activating"}})
        self.queue()
        with patch.object(r,"smoke"):
            with self.assertRaises(ValueError): r.activate(self.root,self.world,self.pub,dict(os.environ))
        self.assertEqual((self.root/"current").resolve(),self.old)

    def test_commit_and_recovery_no_downgrade(self):
        self.queue(2)
        with patch.object(r,"smoke"):
            j=r.activate(self.root,self.world,self.pub,dict(os.environ))
        r.commit(self.root,j)
        r.recover(self.root,self.world)
        self.assertEqual((self.root/"current").resolve(),Path(j["new"]))
        self.assertEqual(r.read(self.root/"software-state.json")["current"],2)
        self.assertFalse((self.root/"trial.json").exists())

    def test_managed_ota_requires_new_launcher_capability(self):
        runtime=Path(self.tmp.name)/"runtime-guard"
        runtime.mkdir()
        self.make_bundle()
        r.state(self.root,phase=r.AVAILABLE,candidate=1)
        ota=SoftwareOTA(self.root,runtime,"https://example.invalid/release.zip",self.pub)
        self.addCleanup(ota.close)
        with patch.dict(os.environ,{"NEONOCEAN_WORLD_MASTER":str(self.world),
                "NEONOCEAN_LAUNCHER_WORLDSET":"2","NEONOCEAN_LAUNCHER_TRIAL_CONFIG":"","NEONOCEAN_LAUNCHER_COGNITION_RESTORE":""}):
            with self.assertRaisesRegex(ValueError,"stable launcher"):
                ota.handle(b"\x01\x02")
            self.assertFalse((runtime/"software-restart").exists())
            self.assertEqual(r.read(self.root/"software-state.json")["phase"],r.AVAILABLE)
            os.environ["NEONOCEAN_LAUNCHER_TRIAL_CONFIG"]="1"
            with self.assertRaisesRegex(ValueError,"stable launcher"):
                ota.handle(b"\x01\x02")
            self.assertFalse((runtime/"software-restart").exists())
            os.environ["NEONOCEAN_LAUNCHER_COGNITION_RESTORE"]="1"
            ota.handle(b"\x01\x02")
            self.assertTrue((runtime/"software-restart").exists())

    def test_owner_only_and_queued_command(self):
        binding=Binding(Path(self.tmp.name)/"binding")
        self.addCleanup(binding.db.close)
        self.assertTrue(binding.display("/a",123456))
        binding.claim("/a","public:00:00:00:00:00:01")
        binding.open()
        binding.display("/b",123456)
        binding.claim("/b","public:00:00:00:00:00:02")
        self.assertTrue(binding.allowed("public:00:00:00:00:00:01","software_control"))
        self.assertFalse(binding.allowed("public:00:00:00:00:00:02","software_control"))
        runtime=Path(self.tmp.name)/"runtime"
        runtime.mkdir()
        ota=SoftwareOTA(self.root,runtime,"https://example.invalid/release.zip",self.pub)
        self.addCleanup(ota.close)
        with self.assertRaises(ValueError): ota.handle(b"\x01\x02")
        self.make_bundle()
        r.state(self.root,phase=r.AVAILABLE,candidate=1)
        with self.assertRaises(ValueError): ota.handle(b"\x01\x02",True)
        ota.handle(b"\x01\x02")
        self.assertTrue((runtime/"software-restart").exists())
        self.assertTrue(ota.installing())
        self.assertEqual(struct.unpack("<BBBBIII",ota.status())[1],r.QUEUED)

    def test_bootstrap_actual_child_switch_and_commit(self):
        self._exercise_bootstrap(True)

    def test_bootstrap_actual_child_failure_rolls_back(self):
        self._exercise_bootstrap(False)

    def _exercise_bootstrap(self,success):
        (self.old/"deployment").mkdir()
        (self.old/"deployment/supervisor.py").write_text(
            'import os,json,sys\nfrom pathlib import Path\np=Path(os.environ["NEONOCEAN_RELEASE_ROOT"])/"software-state.json"\nd=json.loads(p.read_text())\nif d.get("phase")==8: sys.exit(0)\nd.update(phase=3,candidate=1)\np.write_text(json.dumps(d))\nsys.exit(75)\n')
        child='import os,time,sys\nfrom pathlib import Path\n'
        if success:
            child+='p=Path(os.environ["NEONOCEAN_RELEASE_ROOT"])/"child-authority.log"\nwith p.open("a") as f: f.write(os.environ.get("NEONOCEAN_SHARED_STABLE_RUNTIME","trial")+"\\n")\nif os.environ.get("NEONOCEAN_SHARED_STABLE_RUNTIME")=="1": sys.exit(0)\nPath(os.environ["NEONOCEAN_LAUNCH_READY"]).touch()\ntime.sleep(5)\n'
        else:
            child+='sys.exit(1)\n'
        self.make_bundle(extra={"deployment/supervisor.py":child.encode()})
        r.state(self.root,phase=r.AVAILABLE,candidate=1)
        # Preserve test runner handlers; launch installs its own.
        import signal
        handlers={sig:signal.getsignal(sig) for sig in (signal.SIGTERM,signal.SIGINT)}
        try:
            with patch.dict(os.environ,{"NEONOCEAN_WORLD_ROOT":str(self.world),"NEONOCEAN_SOFTWARE_PUBLIC_KEY":str(self.pub)}),patch.object(r,"smoke"):
                self.assertEqual(r.launch(self.root,False),0)
        finally:
            for sig,handler in handlers.items(): signal.signal(sig,handler)
        result=r.read(self.root/"software-state.json")
        self.assertEqual(result["phase"],r.INSTALLED if success else r.ROLLED_BACK)
        self.assertEqual(result["current"],1 if success else 0)
        self.assertFalse((self.root/"trial.json").exists())
        if success:
            self.assertEqual((self.root/"child-authority.log").read_text().splitlines(),["trial","1"])

    def test_repository_default_release_configuration(self):
        key,url=r.software_config({},self.tmp.name)
        self.assertEqual(key,str(Path(self.tmp.name)/".config/neonocean/software-public.pem"))
        self.assertEqual(url,"https://github.com/crazypoo/NeonOcean_Raspberry/releases/latest/download/neonocean-release.zip")
        key,url=r.software_config({"NEONOCEAN_SOFTWARE_PUBLIC_KEY":str(self.pub),"NEONOCEAN_SOFTWARE_URL":"https://example.invalid/custom.zip"},self.tmp.name)
        self.assertEqual(key,str(self.pub))
        self.assertEqual(url,"https://example.invalid/custom.zip")
        self.assertEqual(r.software_config({"NEONOCEAN_SOFTWARE_PUBLIC_KEY":""},self.tmp.name)[0],"")

    def test_native_elf_packaging_guard(self):
        from tools.build_software_bundle import native_payload
        folder=Path(self.tmp.name)/"native"
        folder.mkdir()
        # Invalid ELF is rejected before any git descriptor lookup.
        (folder/"libneon_motion.linux.template_release.arm64.so").write_bytes(b"not ELF")
        with self.assertRaisesRegex(ValueError,"ELF"):
            native_payload(self.root,"HEAD",folder,"aarch64")
        with self.assertRaisesRegex(ValueError,"specific architecture"):
            native_payload(self.root,"HEAD",folder,"any")
