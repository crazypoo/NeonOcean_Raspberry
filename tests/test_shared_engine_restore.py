"""End-to-end disposable migration using actual Godot snapshots and restores."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from services import shared_offline_apply as apply, shared_world_fence as fence
from services import shared_transfer_plan as planner, shared_transaction as tx, shared_identity as keys
from services.shared_ledger_gate import require_inventory
from services.world_store import WorldStore
from services.worlds import Worlds

REPO=Path(__file__).resolve().parents[1]

@unittest.skipUnless(os.environ.get("NEONOCEAN_RUN_SHARED_RESTORE")=="1","actual Godot disposable world fixture required")
class SharedEngineRestoreTests(unittest.TestCase):
    def test_actual_engine_migration_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def godot(phase):
                result=subprocess.run([os.environ["GODOT_BIN"],"--headless","--path",str(REPO/"godot"),
                    "--script","res://tests/shared_world_restore_test.gd"],env={**os.environ,
                    "NEONOCEAN_NATIVE":"0","NEONOCEAN_SHARED_RESTORE_DIR":tmp,
                    "NEONOCEAN_SHARED_RESTORE_PHASE":phase},stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                    text=True,timeout=120)
                self.assertEqual(result.returncode,0,result.stdout)
                self.assertNotIn("SCRIPT ERROR",result.stdout)
                self.assertNotIn("ERROR:",result.stdout)
                self.assertIn("SHARED actual engine migration "+phase+": PASS",result.stdout)
            godot("generate")
            before=[json.loads((root/f"before-{i}.json").read_text()) for i in range(2)]
            def identities(d):
                return {c["uuid"] for c in d["world"]["creatures"]}
            ids=[identities(d) for d in before]
            self.assertFalse(ids[0]&ids[1])
            migrant=next(c for c in before[0]["world"]["creatures"] if c["spec"]["id"]=="humpback_whale")
            uid=migrant["uuid"]
            paths=[root/"source",root/"target"]
            snapshots=[]
            for path,data in zip(paths,before):
                require_inventory(data)
                with_store=WorldStore(path)
                try:
                    with_store.save(data,now=1000)
                    snapshots.append(with_store.load())
                finally: with_store.close()
            # A separate local world can continue while the active world
            # remains fenced. Prepare it BEFORE the migration epoch is signed.
            other_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
            worlds=Worlds(paths[0])
            with worlds.locked():
                manifest=worlds.read()
                manifest["worlds"][other_id]={"id":other_id,"config":before[1]["bootstrap"]["config"],"backgroundPolicy":"continue"}
                worlds.commit(manifest)
            other_store=WorldStore(worlds.world_root(other_id))
            try: other_head=other_store.save(before[1],now=1000)
            finally: other_store.close()
            ak,a,ap=keys.device(root/"identity-a")
            bk,b,bp=keys.device(root/"identity-b")
            pins={a:ap,b:bp}
            plan=planner.plan(*snapshots,uid,REPO,source_owner=a,target_owner=b,
                source_epoch=fence.maintenance_epoch(Worlds(paths[0]).context(),a),
                target_epoch=fence.maintenance_epoch(Worlds(paths[1]).context(),b),request_id="7"*64,now=1001)
            self.assertTrue(plan["candidate"],plan.get("reasons"))
            value=plan["intent"];proof=keys.sign(ak,tx.transcript(value,"prepare")).hex()
            for path,owner in zip(paths,(a,b)):
                fence.reserve_active(path,value,plan["manifest"],proof,pins,owner)
            for path,key in zip(paths,(ak,bk)):
                staged=apply.stage(path,*snapshots,value,proof,pins,key,REPO,confirm=apply.CONFIRM,now=1001)
            from deployment.shared_pending_background import run_chunk
            scope=worlds.context()
            self.assertRaises(ValueError,fence.require_startable,paths[0])
            background_env={k:v for k,v in os.environ.items() if k in ("HOME","PATH","GODOT_BIN")}
            background_env.update(NEONOCEAN_BACKGROUND_EXPERIMENT="1",NEONOCEAN_SHARED_PENDING_BACKGROUND="1",NEONOCEAN_NATIVE="0",NEONOCEAN_OTA_ROOT=str(root/"ota"))
            receipt=run_chunk(worlds,"legacy",background_env,seconds=1)
            self.assertIsNotNone(receipt)
            self.assertEqual(receipt["id"],other_id)
            self.assertGreater(receipt["head"],other_head)
            self.assertGreater(receipt["ticks"],0)
            self.assertEqual(worlds.context(),scope)
            self.assertEqual(worlds.snapshot("legacy"),snapshots[0])
            self.assertEqual(apply.inspect(paths[0],value["id"],ak,pins,confirm=apply.CONFIRM)["phase"],"staged")
            # Both existing owners are staged. The explicit local source
            # opt-in obtains the prepared receipt through real TLS, then
            # all subsequent decisions and releases use the same transport.
            import ipaddress
            import threading
            from unittest.mock import patch
            from services import shared_terminal_link as link, shared_tls as tls
            ac=tls.certificate(root/"identity-a")[3]
            bc=tls.certificate(root/"identity-b")[3]
            net=ipaddress.IPv4Network("192.168.1.0/24")
            source=link.Endpoint(paths[0],root/"identity-a",tls.Trust([bc.read_text()]),value,net,confirm=apply.CONFIRM)
            target=link.Endpoint(paths[1],root/"identity-b",tls.Trust([ac.read_text()]),value,net,confirm=apply.CONFIRM)
            self.assertEqual(source.state()["phase"],"staged")
            self.assertFalse(source.state()["released"])
            self.assertEqual(target.state()["phase"],"staged")
            with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
                listeners=[];threads=[]
                try:
                    for endpoint in (source,target):
                        listener=link.Listener(endpoint,"127.0.0.1",0)
                        listeners.append(listener)
                        thread=threading.Thread(target=listener.serve,daemon=True)
                        threads.append(thread);thread.start()
                    self.assertEqual(source.tick("127.0.0.1",listeners[1].port)["phase"],"staged")
                    exported=source.tick("127.0.0.1",listeners[1].port,auto_export=True)
                    self.assertEqual(exported["phase"],"exported")
                    self.assertFalse(exported["released"])
                    # Partition BEFORE target import. Source may resume only
                    # with the explicitly enabled in-transit permit.
                    listeners[1].close();threads[1].join(7)
                    self.assertFalse(source.tick("127.0.0.1",listeners[1].port)["released"])
                    waiting=source.tick(resume_in_transit=True)
                    self.assertTrue(waiting["released"])
                    self.assertTrue(waiting["deliveryPending"])
                    terminal_source=worlds.snapshot("legacy")
                    self.assertEqual(target.state()["phase"],"staged")
                    godot("resume_source")
                    current_source=worlds.snapshot("legacy")
                    self.assertGreater(current_source["snapshotId"],terminal_source["snapshotId"])
                    self.assertEqual(identities(current_source["data"]),ids[0]-{uid})
                    require_inventory(current_source["data"])
                    self.assertEqual(Worlds(paths[1]).snapshot("legacy"),snapshots[1])
                    self.assertTrue(source.tick("127.0.0.1",listeners[1].port)["deliveryPending"])
                    # Import commits the verified source proof and terminal
                    # snapshot before independent permit publication. Simulate
                    # interruption at this exact barrier and then lose source.
                    from services import shared_independent_release as release
                    real_publish=release.settlement.put_once
                    def interrupted(directory,name,value):
                        if name=="release.json": raise OSError("interrupted target permit publication")
                        return real_publish(directory,name,value)
                    with patch.object(release.settlement,"put_once",side_effect=interrupted):
                        with self.assertRaises(OSError):
                            target.tick("127.0.0.1",listeners[0].port)
                    terminal_target=Worlds(paths[1]).snapshot("legacy")
                    self.assertEqual(target.state()["phase"],"imported")
                    self.assertFalse(target.state()["released"])
                    listeners[0].close();threads[0].join(7)
                    restarted=link.Endpoint(paths[1],root/"identity-b",tls.Trust([ac.read_text()]),value,net,confirm=apply.CONFIRM)
                    imported=restarted.tick()
                    self.assertEqual(imported["phase"],"imported")
                    self.assertTrue(imported["released"])
                    self.assertEqual(Worlds(paths[1]).snapshot("legacy"),terminal_target)
                    godot("resume_target")
                    current_target=Worlds(paths[1]).snapshot("legacy")
                    self.assertGreater(current_target["snapshotId"],terminal_target["snapshotId"])
                    self.assertEqual(identities(current_target["data"]),ids[1]|{uid})
                    require_inventory(current_target["data"])
                    target=restarted
                    retry=link.Listener(target,"127.0.0.1",0)
                    listeners.append(retry)
                    thread=threading.Thread(target=retry.serve,daemon=True)
                    threads.append(thread);thread.start()
                    acknowledged=source.tick("127.0.0.1",retry.port)
                    self.assertTrue(acknowledged["released"])
                    self.assertFalse(acknowledged["deliveryPending"])
                    self.assertEqual(worlds.snapshot("legacy"),current_source)
                    self.assertEqual(target.tick(),imported)
                    self.assertEqual(Worlds(paths[1]).snapshot("legacy"),current_target)
                finally:
                    for listener in listeners: listener.close()
                    for thread in threads: thread.join(7)
            for i,path in enumerate(paths):
                store=WorldStore(path,readonly=True)
                try: after=store.load()["data"]
                finally: store.close()
                # Verify exact transfer conservation at terminal snapshots,
                # before independent ticks introduce normal ecological flux.
                after=(terminal_source if i==0 else terminal_target)["data"]
                (root/f"after-{i}.json").write_text(json.dumps(after,allow_nan=False))
            godot("restore")
            restored=[json.loads((root/f"restored-{i}.json").read_text()) for i in range(2)]
            for data in restored: require_inventory(data)
            self.assertEqual(identities(restored[0]),ids[0]-{uid})
            self.assertEqual(identities(restored[1]),ids[1]|{uid})
            actual=next(c for c in restored[1]["world"]["creatures"] if c["uuid"]==uid)
            for k in ("age_seconds","structural_mass","digest_mass","gut_waste","health"):
                self.assertAlmostEqual(actual[k],migrant[k],places=7,msg=k)
            self.assertEqual(actual["genome"],migrant["genome"])
            self.assertIsNone(restored[1]["life"]["lineage"][uid]["removed_at"])
            self.assertIsNotNone(restored[0]["life"]["lineage"][uid]["removed_at"])
            self.assertAlmostEqual(sum(d["balance"]["sixPoolGate"]["current"] for d in before),
                                   sum(d["balance"]["sixPoolGate"]["current"] for d in restored),places=6)
            for path in paths:
                with self.assertRaises(ValueError): fence.require_startable(path)

            # Both permits were issued by owner-side network ticks.
            # Strict administrative guards remain blocked.
            permits=[fence.require_startable(path,independent_release=True) for path in paths]
            self.assertEqual([p["phase"] for p in permits],["exported","imported"])
            godot("resume")
            for i,path in enumerate(paths):
                store=WorldStore(path,readonly=True)
                try: resumed=store.load()
                finally: store.close()
                self.assertGreater(resumed["snapshotId"],permits[i]["head"])
                self.assertFalse(resumed["recovered"])
                self.assertEqual(identities(resumed["data"]),identities(restored[i]))
                require_inventory(resumed["data"])
                self.assertEqual(fence.require_startable(path,independent_release=True),permits[i])


    def test_actual_v2_resident_escrow_latest_target(self):
        from services import shared_v2_store as v2
        import time
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def godot(phase):
                result=subprocess.run([os.environ["GODOT_BIN"],"--headless","--path",str(REPO/"godot"),
                    "--script","res://tests/shared_world_restore_test.gd"],env={**os.environ,
                    "NEONOCEAN_NATIVE":"0","NEONOCEAN_SHARED_RESTORE_DIR":tmp,
                    "NEONOCEAN_SHARED_RESTORE_PHASE":phase},stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                    text=True,timeout=120)
                self.assertEqual(result.returncode,0,result.stdout)
                self.assertNotIn("SCRIPT ERROR",result.stdout)
                self.assertNotIn("ERROR:",result.stdout)
            godot("generate")
            source,target=root/"source",root/"target"
            before=[json.loads((root/f"before-{i}.json").read_text()) for i in range(2)]
            ak,a,ap=keys.device(root/"identity-a");bk,b,bp=keys.device(root/"identity-b")
            pins={a:ap,b:bp};confirm=v2.CONFIRM
            def read(path):
                store=WorldStore(path,readonly=True)
                try: return store.load()
                finally: store.close()
            def ids(d): return {c["uuid"] for c in d["world"]["creatures"]}
            for path,key,d in zip((source,target),(ak,bk),before):
                store=WorldStore(path)
                try: store.save(d)
                finally: store.close()
                v2.enroll(path,key,confirmation=confirm)
            original=read(target)
            uid=next(c["uuid"] for c in before[0]["world"]["creatures"] if c["spec"]["id"]=="humpback_whale")
            offered=v2.offer(target,bk,a,uid,"8"*64,REPO,confirmation=confirm)
            # Target runs before export and again while migrant in transit.
            godot("resume_target")
            capsule=v2.export(source,ak,pins,offered,original,REPO,confirmation=confirm)
            exported=read(source)
            self.assertEqual(ids(exported["data"]),ids(before[0])-{uid})
            require_inventory(exported["data"])
            godot("resume_source")
            godot("resume_target")
            current=read(target)
            self.assertGreater(current["snapshotId"],offered["body"]["head"])
            self.assertGreater(current["data"]["world"]["elapsed"],original["data"]["world"]["elapsed"])
            receipt=v2.import_resident(target,bk,pins,capsule,REPO,confirmation=confirm)
            arrived=read(target)
            self.assertEqual(ids(arrived["data"]),ids(current["data"])|{uid})
            self.assertEqual(arrived["data"]["world"]["elapsed"],current["data"]["world"]["elapsed"])
            require_inventory(arrived["data"])
            self.assertAlmostEqual(arrived["data"]["balance"]["sixPoolGate"]["current"]-current["data"]["balance"]["sixPoolGate"]["current"],sum(capsule["body"]["mass"].values()),places=6)
            self.assertEqual(v2.import_resident(target,bk,pins,capsule,REPO,confirmation=confirm),receipt)
            self.assertEqual(read(target),arrived)
            godot("resume")
            for path in (source,target):
                final=read(path)
                require_inventory(final["data"])
                self.assertIsNotNone(fence.require_startable(path,independent_release=True))
            self.assertNotIn(uid,ids(read(source)["data"]))
            self.assertIn(uid,ids(read(target)["data"]))


    def test_actual_v2_frame_boundary_no_engine_restart(self):
        from services import shared_v2_store as v2, shared_tls as tls
        from services.shared_independent_release import atomic_private
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def godot(phase,env=None):
                result=subprocess.run([os.environ["GODOT_BIN"],"--headless","--path",str(REPO/"godot"),
                    "--script","res://tests/shared_world_restore_test.gd"],env={**os.environ,
                    "NEONOCEAN_NATIVE":"0","NEONOCEAN_SHARED_RESTORE_DIR":tmp,
                    "NEONOCEAN_SHARED_RESTORE_PHASE":phase,**(env or {})},
                    stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
                self.assertEqual(result.returncode,0,result.stdout)
                self.assertNotIn("SCRIPT ERROR",result.stdout)
                self.assertNotIn("ERROR:",result.stdout)
            godot("generate")
            paths=[root/"source",root/"target"]
            identities=[keys.device(root/"identity-a"),keys.device(root/"identity-b")]
            ak,a,ap=identities[0];bk,b,bp=identities[1]
            pins={a:ap,b:bp}
            before=[json.loads((root/f"before-{i}.json").read_text()) for i in range(2)]
            for path,(key,_,_),data in zip(paths,identities,before):
                store=WorldStore(path)
                try: store.save(data)
                finally: store.close()
                v2.enroll(path,key,confirmation=v2.CONFIRM)
            uid=next(c["uuid"] for c in before[0]["world"]["creatures"] if c["spec"]["id"]=="humpback_whale")
            def read(path):
                store=WorldStore(path,readonly=True)
                try: return store.load()
                finally: store.close()
            def frame(index,request):
                path=paths[index];runtime=root/f"runtime-{index}";runtime.mkdir(mode=0o700)
                config=root/f"config-{index}.json"
                identity=root/("identity-a" if index==0 else "identity-b")
                peer=root/("identity-b" if index==0 else "identity-a")
                atomic_private(config,tx.canonical({"version":2,"confirmation":v2.CONFIRM,
                    "identityRoot":str(identity),"peerCertificate":tls.certificate(peer)[3].read_text(),"worldRoot":str(path)}))
                atomic_private(runtime/"v2-frame-request.json",tx.canonical(request))
                godot("frame_source" if index==0 else "frame_target",{"NEONOCEAN_SHARED_V2_FRAME":"1","NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(config),"NEONOCEAN_RUNTIME_DIR":str(runtime)})
                receipt=json.loads((runtime/"v2-frame-result.json").read_text())
                self.assertTrue(receipt["ok"])
                self.assertTrue(receipt["changed"])
                self.assertGreater(read(path)["snapshotId"],receipt["snapshotId"])
            original=read(paths[1])
            offer=v2.offer(paths[1],bk,a,uid,"6"*64,REPO,confirmation=v2.CONFIRM)
            frame(0,{"kind":"export","offer":offer,"targetSnapshot":original})
            store=WorldStore(paths[0],readonly=True)
            try: capsule=v2.existing(store.db,"6"*64,"export")["capsule"]
            finally: store.close()
            frame(1,{"kind":"import","capsule":capsule})
            final=[read(p) for p in paths]
            for x in final: require_inventory(x["data"])
            from services import shared_runtime
            for path in paths:
                with self.assertRaises(ValueError): shared_runtime.active(path,REPO)
                view=shared_runtime.active(path,REPO,allow_v2=True)
                self.assertEqual(view["snapshotId"],read(path)["snapshotId"])
            self.assertNotIn(uid,{c["uuid"] for c in final[0]["data"]["world"]["creatures"]})
            self.assertIn(uid,{c["uuid"] for c in final[1]["data"]["world"]["creatures"]})
