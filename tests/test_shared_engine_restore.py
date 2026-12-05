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
    @unittest.skipUnless(os.environ.get("NEONOCEAN_SHARED_PARTITION_NATIVE")=="1","actual native engine required")
    def test_actual_birth_engine_preflight(self):
        from services.shared_birth_fence import checked_engine_result
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            env={**os.environ,"NEONOCEAN_NATIVE":"1","NEONOCEAN_REQUIRE_NATIVE":"1",
                 "NEONOCEAN_SHARED_RESTORE_DIR":tmp,"NEONOCEAN_SHARED_RESTORE_PHASE":"generate"}
            def run(script,env):
                result=subprocess.run([os.environ["GODOT_BIN"],"--headless","--path",str(REPO/"godot"),
                    "--script",script],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
                self.assertEqual(result.returncode,0,result.stdout)
                self.assertNotIn("SCRIPT ERROR",result.stdout)
                self.assertNotIn("ERROR:",result.stdout)
            run("res://tests/shared_world_restore_test.gd",env)
            data=json.loads((root/"before-0.json").read_text())
            require_inventory(data)
            parent=next(c for c in data["world"]["creatures"] if c["spec"]["id"]=="humpback_whale")
            # A real exact snapshot must be rejected for the opposite sex.
            role="father" if parent["sex"]=="female" else "mother"
            payload=json.dumps({"data":data,"uuid":parent["uuid"],"role":role},allow_nan=False)
            (root/"input.json").write_text(payload)
            env["NEONOCEAN_SHARED_BIRTH_CHECK_DIR"]=tmp
            run("res://core/shared_birth_preflight.gd",env)
            result=checked_engine_result(json.loads((root/"result.json").read_text()))
            self.assertFalse(result["eligible"])
            self.assertIn("parent",result["reasons"])
            self.assertAlmostEqual(result["gestationSeconds"],31557600*11/12)
            self.assertEqual((root/"input.json").read_text(),payload)

    @unittest.skipUnless(os.environ.get("NEONOCEAN_SHARED_PARTITION_NATIVE")=="1","actual native engine required")
    def test_actual_birth_engine_preflight_shared_reservation(self):
        import struct
        from services.evolution_contract import exact_genome, BOUNDS
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            env={**os.environ,"NEONOCEAN_NATIVE":"1","NEONOCEAN_REQUIRE_NATIVE":"1",
                 "NEONOCEAN_SHARED_RESTORE_DIR":tmp,"NEONOCEAN_SHARED_RESTORE_PHASE":"generate_birth"}
            def run(script):
                result=subprocess.run([os.environ["GODOT_BIN"],"--headless","--path",str(REPO/"godot"),
                    "--script",script],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
                self.assertEqual(result.returncode,0,result.stdout)
                self.assertNotIn("SCRIPT ERROR",result.stdout)
                self.assertNotIn("ERROR:",result.stdout)
            run("res://tests/shared_world_restore_test.gd")
            data=json.loads((root/"before-0.json").read_text())
            mother=next(c for c in data["world"]["creatures"] if c["spec"]["id"]=="humpback_whale")
            # Explicit isolated fixture: no local father, one ready mother.
            mother.update(sex="female",health=95,energy=90,satiety=90,stress=0,stage="adult",brooding=False,partner_uuid="")
            data["life"]["lineage"][mother["uuid"]]["sex"]="female"
            genes=exact_genome(mother,"genome")
            from services import shared_birth_identity as identity, shared_v2_capsule as cap
            from services import shared_birth_outcome as outcome, shared_birth_release as birth_release
            from services import shared_gestation_progress as progress, shared_independent_release as independent
            from services import shared_migration_authority as authority
            from unittest.mock import patch
            paternal=json.loads((root/"before-1.json").read_text())
            dad=next(c for c in paternal["world"]["creatures"] if c["spec"]["id"]=="humpback_whale")
            father=dad["uuid"]
            dad["sex"]="male"
            paternal["life"]["lineage"][father]["sex"]="male"
            paternal_genes=exact_genome(dad,"genome")
            worlds=[root/"source",root/"target"]
            devices=[keys.device(root/"birth-mother"),keys.device(root/"birth-father")]
            pins={owner:pub for _,owner,pub in devices}
            opening=[]
            for path,snapshot in zip(worlds,(data,paternal)):
                store=WorldStore(path)
                try:
                    store.save(snapshot,now=1000)
                    opening.append(store.load())
                finally: store.close()
            endpoints=[{"owner":devices[i][1],"epoch":fence.maintenance_epoch(Worlds(worlds[i]).context(),devices[i][1]),
                        "revision":opening[i]["snapshotId"],"headDigest":planner.hash_snapshot(opening[i]["data"]),
                        "uuid":uid} for i,uid in enumerate((mother["uuid"],father))]
            proposal=identity.proposal("a"*64,*endpoints)
            child=proposal["body"]["childUUID"]
            duration=31557600*11/12
            full_plan={"version":1,"request":"a"*64,"proposalDigest":proposal["digest"],"pairDigest":"e"*64,
                       "mother":endpoints[0],"father":endpoints[1],"childUUID":child,"childOwner":devices[0][1],
                       "species":"humpback_whale","reservedOffspring":1,"gestationSeconds":duration}
            row={"kind":"live","carrier":mother["uuid"],"parents":[mother["uuid"],father],"generation":max(mother["generation"],dad["generation"])+1,
                 "count":1,"spec":mother["spec"],"genome_a":genes,"genome_b":paternal_genes,"geneticsVersion":1,
                 "pos":mother["pos"],"remaining_biological":duration,"due":data["life"]["clock"]+duration,
                 "sharedGestation":{"father":father,"generation":dad["generation"],"genome":paternal_genes,"childUUID":child,"planDigest":cap.hash_value(full_plan)}}
            for target,key in ((row,"genome_a"),(row,"genome_b"),(row["sharedGestation"],"genome")):
                target[key+"F64"]={trait:struct.pack("<d",target[key][trait]).hex() for trait in BOUNDS}
            (root/"input.json").write_text(json.dumps({"data":data,"brood":row},allow_nan=False))
            env["NEONOCEAN_SHARED_GESTATION_DIR"]=tmp
            run("res://core/shared_gestation_materialize.gd")
            after=json.loads((root/"result.json").read_text());require_inventory(after)
            self.assertEqual({c["uuid"] for c in data["world"]["creatures"]},{c["uuid"] for c in after["world"]["creatures"]})
            self.assertNotIn(father,after["life"]["lineage"])
            self.assertNotIn(child,after["life"]["lineage"])
            held=[b for b in after["life"]["broods"] if b.get("sharedGestation")]
            self.assertEqual(len(held),1)
            self.assertEqual(held[0]["parents"],row["parents"])
            for k in ("father","generation","childUUID","planDigest"):
                self.assertEqual(held[0]["sharedGestation"][k],row["sharedGestation"][k])
            self.assertEqual(exact_genome(held[0]["sharedGestation"],"genome"),paternal_genes)
            self.assertEqual(exact_genome(held[0],"genome_a"),genes)
            self.assertEqual(exact_genome(held[0],"genome_b"),paternal_genes)
            self.assertEqual(held[0]["remaining_biological"],duration)
            self.assertTrue(next(c for c in after["world"]["creatures"] if c["uuid"]==mother["uuid"])["brooding"])
            self.assertAlmostEqual(data["balance"]["sixPoolGate"]["current"],after["balance"]["sixPoolGate"]["current"],places=6)
            # Continue the saved, genuinely immature brood through real
            # simulation frames; no caller-supplied biological elapsed time.
            from services.shared_gestation_progress import validate_step
            plan={"childUUID":child,"mother":{"uuid":mother["uuid"]},"father":{"uuid":father}}
            env["NEONOCEAN_SHARED_GESTATION_BIRTH"]="1"
            (root/"input.json").write_text(json.dumps({"data":after,"childUUID":child,"ticks":90},allow_nan=False))
            run("res://core/shared_gestation_advance.gd")
            advanced=json.loads((root/"result.json").read_text())
            state,remaining=validate_step(after,advanced,plan,90)
            self.assertEqual(state,"gestating")
            self.assertLess(remaining,duration)
            self.assertNotIn(child,advanced["life"]["lineage"])
            (root/"input.json").write_text(json.dumps({"data":advanced,"childUUID":child,"ticks":90},allow_nan=False))
            run("res://core/shared_gestation_advance.gd")
            resumed=json.loads((root/"result.json").read_text())
            state,next_remaining=validate_step(advanced,resumed,plan,90)
            self.assertEqual(state,"gestating")
            self.assertLess(next_remaining,remaining)
            checkpoint_body={"version":1,"request":full_plan["request"],"planDigest":cap.hash_value(full_plan),
                "childUUID":child,"sequence":1,"previousDigest":cap.hash_value(after),
                "snapshotDigest":cap.hash_value(advanced),"ticks":90,"state":"gestating","remaining":remaining}
            self.assertEqual(progress.verify_record(advanced,cap.signed(progress.DOMAIN,checkpoint_body,devices[0][0]),full_plan,pins),checkpoint_body)
            for change in ({"remaining":remaining+1},{"state":"mature","remaining":0},{"state":"born","remaining":0},
                           {"previousDigest":"invalid"},{"version":True}):
                forged=cap.signed(progress.DOMAIN,{**checkpoint_body,**change},devices[0][0])
                with self.assertRaises(ValueError): progress.verify_record(advanced,forged,full_plan,pins)
            # The detached fixture represents an already mature conception.
            # The delivery worker itself never shortens a biological countdown.
            env["NEONOCEAN_SHARED_GESTATION_BIRTH"]="1"
            row["remaining_biological"]=0
            row["due"]=data["life"]["clock"]
            (root/"input.json").write_text(json.dumps({"data":data,"brood":row,"deliver":True},allow_nan=False))
            run("res://core/shared_gestation_materialize.gd")
            delivered=json.loads((root/"result.json").read_text());require_inventory(delivered)
            self.assertEqual({c["uuid"] for c in delivered["world"]["creatures"]},
                             {c["uuid"] for c in data["world"]["creatures"]}|{child})
            calf=next(c for c in delivered["world"]["creatures"] if c["uuid"]==child)
            self.assertEqual(calf["parents"],row["parents"])
            self.assertEqual(calf["stage"],"juvenile")
            self.assertNotIn(father,delivered["life"]["lineage"])
            self.assertIn(child,delivered["life"]["lineage"][mother["uuid"]]["children"])
            self.assertFalse(any(b.get("sharedGestation") for b in delivered["life"]["broods"]))
            self.assertEqual(delivered["life"]["births"],data["life"]["births"]+1)
            actual_mother=next(c for c in delivered["world"]["creatures"] if c["uuid"]==mother["uuid"])
            self.assertFalse(actual_mother["brooding"])
            funding=mother["structural_mass"]+mother["digest_mass"]-actual_mother["structural_mass"]-actual_mother["digest_mass"]
            self.assertAlmostEqual(funding,calf["structural_mass"],places=6)
            self.assertAlmostEqual(data["balance"]["sixPoolGate"]["current"],delivered["balance"]["sixPoolGate"]["current"],places=6)
            from services.shared_birth_outcome import project
            remote=project(delivered,{**plan,"species":"humpback_whale"},"born")
            self.assertEqual(remote["uuid"],child)
            self.assertEqual(remote["genome"],exact_genome(calf,"genome"))
            self.assertEqual(remote["parents"],row["parents"])
            # Boundary fixture: actual terminal native capture substitutes
            # for months of gestation. Upstream commitment is seeded; all
            # promotion, signature, hold, save and restart paths are real.
            receipt=cap.signed(progress.DOMAIN,{"version":1,"request":full_plan["request"],
                "planDigest":cap.hash_value(full_plan),"childUUID":child,"sequence":1,
                "previousDigest":cap.hash_value(after),"snapshotDigest":cap.hash_value(delivered),
                "ticks":90,"state":"born","remaining":0},devices[0][0])
            terminal=cap.signed(outcome.DOMAIN,{"version":1,"request":full_plan["request"],
                "planDigest":cap.hash_value(full_plan),"childUUID":child,"childOwner":full_plan["childOwner"],
                "progress":receipt,"child":remote},devices[0][0])
            ack=cap.signed(outcome.ACK,outcome.statement(full_plan,terminal),devices[1][0])
            evidence=[]
            for i,path in enumerate(worlds):
                ep=endpoints[i];role=("mother","father")[i];key=devices[i][0]
                seal={"version":1,"kind":"shared_birth_fenced_v1","owner":ep["owner"],"id":full_plan["request"],
                      "head":ep["revision"],"digest":ep["headDigest"],"proposalDigest":proposal["digest"],
                      "epoch":ep["epoch"],"externalQuarantine":True}
                authority.hold(path,seal,key,create=True)
                apply.seal_create(path,seal)
                evidence.append(independent.location(path).parent)
                store=WorldStore(path)
                try:
                    with store.db:
                        if i==0:
                            store.db.execute("CREATE TABLE "+progress.TABLE+"(request TEXT PRIMARY KEY,payload BLOB NOT NULL,receipt BLOB NOT NULL)")
                            store.db.execute("INSERT INTO "+progress.TABLE+" VALUES(?,?,?)",
                                             (full_plan["request"],tx.canonical(delivered),tx.canonical(receipt)))
                            independent.atomic_private(evidence[i]/"birth-gestation-progress.json",tx.canonical({"data":delivered,"receipt":receipt}))
                        outcome.record(store,evidence[i],full_plan,role,terminal,ack,pins)
                finally: store.close()
                with self.assertRaises(ValueError): fence.require_startable(path,independent_release=True)
            permits=[]
            for i,path in enumerate(worlds):
                role=("mother","father")[i]
                with patch.object(birth_release.parent,"committed",return_value=(full_plan,role,evidence[i],None)):
                    if i==0:
                        with patch.object(birth_release,"publish_committed",side_effect=RuntimeError("power loss after commit")):
                            with self.assertRaisesRegex(RuntimeError,"power loss"):
                                birth_release.issue(path,full_plan["request"],devices[i][0],pins,confirm=apply.CONFIRM)
                        self.assertFalse(independent.present(path))
                        with self.assertRaises(ValueError): fence.require_startable(path,independent_release=True)
                        permit=birth_release.recover_publication(path)
                        self.assertIsNotNone(permit)
                    else:
                        permit=birth_release.issue(path,full_plan["request"],devices[i][0],pins,confirm=apply.CONFIRM)
                permits.append(permit)
                self.assertEqual(permit,birth_release.issue(path,full_plan["request"],devices[i][0],pins,confirm=apply.CONFIRM))
                self.assertEqual(permit,fence.require_startable(path,independent_release=True))
                self.assertIsNone(birth_release.recover_publication(path))
                with self.assertRaises(ValueError): fence.require_startable(path)
            self.assertGreater(permits[0]["head"],opening[0]["snapshotId"])
            self.assertEqual(permits[1]["head"],opening[1]["snapshotId"])
            env.pop("NEONOCEAN_SHARED_GESTATION_DIR",None)
            env.pop("NEONOCEAN_SHARED_GESTATION_BIRTH",None)
            env["NEONOCEAN_SHARED_RESTORE_PHASE"]="resume"
            env["NEONOCEAN_SHARED_INDEPENDENT_RELEASE"]="1"
            previous=[p["head"] for p in permits]
            for restart in range(2):
                for name in ("source","target"):
                    (root/f"resume-{name}.json").unlink(missing_ok=True)
                run("res://tests/shared_world_restore_test.gd")
                for i,name in enumerate(("source","target")):
                    result=json.loads((root/f"resume-{name}.json").read_text())
                    self.assertEqual(Path(result["root"]).resolve(),worlds[i].resolve())
                    self.assertEqual(result["base"],previous[i])
                    self.assertGreater(result["head"],previous[i])
                    previous[i]=result["head"]
                    reopened=WorldStore(worlds[i],readonly=True)
                    try: self.assertEqual(reopened.load()["snapshotId"],previous[i])
                    finally: reopened.close()
            for i,path in enumerate(worlds):
                store=WorldStore(path)
                try:
                    current=store.load()
                    require_inventory(current["data"])
                    self.assertGreater(current["snapshotId"],permits[i]["head"])
                    self.assertEqual(independent.guard(path,store.db),permits[i])
                    from services import shared_runtime
                    view=shared_runtime.active(path,REPO,allow_settled=True)
                    self.assertEqual(view["snapshotId"],current["snapshotId"])
                    with self.assertRaises(ValueError): shared_runtime.active(path,REPO)
                    self.assertEqual(sum(c["uuid"]==child for c in current["data"]["world"]["creatures"]),1 if i==0 else 0)
                    with self.assertRaises(ValueError): store.save(current["data"])
                finally: store.close()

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


    def test_actual_mineral_escrow_engine_restore(self):
        self.resource_escrow_engine_restore(False)

    def test_actual_stock_escrow_engine_restore(self):
        self.resource_escrow_engine_restore(True)

    @unittest.skipUnless(os.environ.get("NEONOCEAN_SHARED_PARTITION_NATIVE")=="1","actual native engine required")
    def test_actual_native_feeding_restore(self):
        self.resource_escrow_engine_restore(True,feeding_supply=True)

    def test_actual_detritus_escrow_engine_restore(self):
        self.resource_escrow_engine_restore(False,organic=True)

    def resource_escrow_engine_restore(self,stock_transfer,organic=False,feeding_supply=False):
        """Commit real engine-generated inventory; recapture under the selected backend.

        Keep the production world sealed. This test restores only detached
        terminal data into a disposable simulation and never publishes a
        release permit.
        """
        from services import shared_mineral_escrow as mineral, shared_boundary_flux as flux
        from services.shared_transfer_plan import hash_snapshot
        native=os.environ.get("NEONOCEAN_SHARED_PARTITION_NATIVE")=="1"
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def godot(phase):
                env={**os.environ,"NEONOCEAN_NATIVE":"1" if native else "0",
                     "NEONOCEAN_REQUIRE_NATIVE":"1" if native else "0",
                     "NEONOCEAN_SHARED_RESTORE_DIR":tmp,"NEONOCEAN_SHARED_RESTORE_PHASE":phase}
                result=subprocess.run([os.environ["GODOT_BIN"],"--headless","--path",str(REPO/"godot"),
                    "--script","res://tests/shared_world_restore_test.gd"],env=env,stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,text=True,timeout=120)
                self.assertEqual(result.returncode,0,result.stdout)
                self.assertNotIn("SCRIPT ERROR",result.stdout)
                self.assertNotIn("ERROR:",result.stdout)
                self.assertIn("SHARED actual engine migration "+phase+": PASS",result.stdout)
            godot("generate_feeding" if feeding_supply else "generate_organic" if organic else "generate")
            before=[json.loads((root/f"before-{i}.json").read_text()) for i in range(2)]
            worlds=[root/"source",root/"target"]
            identities=[keys.device(root/f"mineral-identity-{i}") for i in range(2)]
            owners=[row[1] for row in identities]
            pins={owner:pub for _,owner,pub in identities}
            def read(i):
                store=WorldStore(worlds[i],readonly=True)
                try: return store.load()
                finally: store.close()
            for i in range(2):
                require_inventory(before[i])
                self.assertGreater(before[i]["ecology"]["nutrients"],0)
                store=WorldStore(worlds[i])
                try: store.save(before[i],now=1000)
                finally: store.close()
            opening=[read(i) for i in range(2)]
            epochs=[fence.maintenance_epoch(Worlds(w).context(),o) for w,o in zip(worlds,owners)]
            request="c"*64
            if organic:
                indices=[i for i,row in enumerate(opening[0]["data"]["ecology"]["detritus"])
                         if row["kind"] in ("feces","detritus") and row["pos"]["$vec2"][0]>=1165]
                self.assertEqual(len(indices),2)
                stages=[mineral.stage_detritus_batch(w,*opening,REPO,indices,identities[i][0],pins,source_index=0,
                            owners=owners,epochs=epochs,request=request,confirm=apply.CONFIRM,now=1001)
                        for i,w in enumerate(worlds)]
                self.assertAlmostEqual(stages[0]["body"]["mass"],7)
            elif feeding_supply:
                from services import shared_feeding_plan as feeding
                subject=json.loads((root/"feeding-subject.json").read_text())["uuid"]
                stages=[feeding.stage_supply(w,*opening,subject,REPO,identities[i][0],pins,source_index=0,
                            owners=owners,epochs=epochs,request=request,confirm=apply.CONFIRM,now=1001)
                        for i,w in enumerate(worlds)]
            elif stock_transfer:
                rows=[]
                for n,k in enumerate(("phyto","zoo","krill"),1):
                    available=min(opening[0]["data"]["balance"]["stocks"][k],
                                  1000-opening[1]["data"]["balance"]["stocks"][k])
                    self.assertGreater(available,.002)
                    rows.append({"id":str(n)*64,"stock":k,"amount":min(1,available/2)})
                stages=[mineral.stage_stock(w,*opening,REPO,rows,identities[i][0],pins,source_index=0,
                            owners=owners,epochs=epochs,request=request,confirm=apply.CONFIRM,now=1001)
                        for i,w in enumerate(worlds)]
            else:
                stages=[mineral.stage(w,*opening,REPO,32,1,identities[i][0],pins,
                            owners=owners,epochs=epochs,request=request,confirm=apply.CONFIRM,now=1001)
                        for i,w in enumerate(worlds)]
            self.assertEqual(stages[0]["body"],stages[1]["body"])
            def commit(i,proof):
                return mineral.apply(worlds[i],request,identities[i][0],pins,proof,confirm=apply.CONFIRM)
            debit=commit(0,stages[1]["prepared"])
            credit=commit(1,debit["receipt"])
            ack=mineral.settle(worlds[0],request,identities[0][0],pins,credit["receipt"],confirm=apply.CONFIRM)
            self.assertTrue(mineral.settle(worlds[1],request,identities[1][0],pins,ack["settlement"],confirm=apply.CONFIRM)["settled"])
            terminals=[read(i) for i in range(2)]
            for i,snap in enumerate(terminals):
                self.assertEqual(hash_snapshot(snap["data"]),stages[0]["body"]["ends"][i]["after"])
                (root/f"after-{i}.json").write_text(json.dumps(snap["data"],allow_nan=False))
            godot("mineral_restore")
            captured=[json.loads((root/f"restored-{i}.json").read_text()) for i in range(2)]
            advanced=[json.loads((root/f"advanced-{i}.json").read_text()) for i in range(2)]
            def total(rows):
                return sum(d["balance"]["sixPoolGate"]["current"] for d in rows)
            self.assertAlmostEqual(total(before),total(captured),places=6)
            for i,(expected,actual,next_tick) in enumerate(zip((s["data"] for s in terminals),captured,advanced)):
                require_inventory(actual);require_inventory(next_tick)
                self.assertEqual({c["uuid"] for c in actual["world"]["creatures"]},
                                 {c["uuid"] for c in before[i]["world"]["creatures"]})
                self.assertAlmostEqual(actual["ecology"]["nutrients"],expected["ecology"]["nutrients"],places=7)
                bands,wanted=flux.cells({"data":expected})
                actual_bands,grid=flux.cells({"data":actual})
                self.assertEqual(bands,actual_bands)
                for row,reference in zip(grid,wanted):
                    for cell,value in zip(row,reference):
                        self.assertAlmostEqual(cell,value,places=7)
                for key in ("mineralIn","mineralOut","externalInput","externalOutput"):
                    self.assertAlmostEqual(actual["balance"]["materialLedger"][key],
                                           expected["balance"]["materialLedger"][key],places=6)
                for k,value in expected["balance"]["stocks"].items():
                    self.assertAlmostEqual(actual["balance"]["stocks"][k],value,places=7)
                if organic:
                    self.assertEqual(actual["ecology"]["detritus"],expected["ecology"]["detritus"])
                    for key in ("detritusAdded","detritusScavenged","detritusMineralized","detritusOverflow","detritusExported"):
                        self.assertAlmostEqual(actual["balance"]["resourceLedger"].get(key,0),
                                               expected["balance"]["resourceLedger"].get(key,0),places=6)
                    self.assertAlmostEqual(next_tick["balance"]["resourceLedger"].get("detritusExported",0),
                                           expected["balance"]["resourceLedger"].get("detritusExported",0),places=6)
                for k in ("stockAdded","stockRemoved"):
                    self.assertAlmostEqual(actual["balance"]["resourceLedger"][k],expected["balance"]["resourceLedger"][k],places=6)
                for k in ("stockImported","importWindow","importUsed"):
                    self.assertAlmostEqual(actual["balance"][k],expected["balance"][k],places=6)
                self.assertGreater(next_tick["world"]["elapsed"],actual["world"]["elapsed"])
                with self.assertRaises(ValueError):
                    fence.require_startable(worlds[i],independent_release=True)
            self.assertEqual([read(i) for i in range(2)],terminals)
            from services import shared_resource_release as resource
            permits=[resource.issue(w,request,identities[i][0],pins,confirm=apply.CONFIRM)
                     for i,w in enumerate(worlds)]
            if feeding_supply:
                credited=read(1)["data"]
                godot("feeding_consume")
                receipt=json.loads((root/"feeding-result.json").read_text())
                fed=read(1);after=fed["data"]
                self.assertEqual(fed["snapshotId"],receipt["head"])
                self.assertAlmostEqual(credited["balance"]["stocks"]["krill"]-after["balance"]["stocks"]["krill"],receipt["taken"],places=6)
                # Godot JSON round-trips IEEE-754 values at its own decimal
                # precision. Permit only serialization-level drift here,
                # not an extra external mass contribution.
                before_material=credited["balance"]["materialLedger"]
                after_material=after["balance"]["materialLedger"]
                for key in ("externalInput","externalOutput"):
                    self.assertAlmostEqual(before_material[key],after_material[key],delta=1e-12)
                self.assertAlmostEqual(credited["balance"]["sixPoolGate"]["current"],after["balance"]["sixPoolGate"]["current"],places=6)
                self.assertAlmostEqual(after["balance"]["resourceLedger"]["stockRemoved"]-credited["balance"]["resourceLedger"]["stockRemoved"],receipt["taken"],places=6)
                self.assertAlmostEqual(after["balance"]["consumed"]-credited["balance"]["consumed"],receipt["taken"],places=6)
                before_whale=next(c for c in credited["world"]["creatures"] if c["uuid"]==subject)
                after_whale=next(c for c in after["world"]["creatures"] if c["uuid"]==subject)
                retained=after_whale["digest_mass"]-before_whale["digest_mass"]
                waste=after_whale["gut_waste"]-before_whale["gut_waste"]
                self.assertGreater(retained,0)
                self.assertGreaterEqual(waste,0)
                self.assertAlmostEqual(retained+waste,receipt["taken"],places=6)
                self.assertAlmostEqual(after_material["digestIn"]-before_material["digestIn"],retained,places=6)
                self.assertAlmostEqual(after_material["gutIn"]-before_material["gutIn"],waste,places=6)
                require_inventory(after)
            godot("resume")
            for i,w in enumerate(worlds):
                resumed=read(i)
                self.assertGreater(resumed["snapshotId"],terminals[i]["snapshotId"])
                require_inventory(resumed["data"])
                self.assertEqual(fence.require_startable(w,independent_release=True),permits[i])
                from services import shared_runtime
                view=shared_runtime.active(w,REPO,allow_settled=True)
                self.assertEqual(view["snapshotId"],resumed["snapshotId"])
                with self.assertRaises(ValueError): shared_runtime.active(w,REPO)
                with self.assertRaises(ValueError): fence.require_startable(w)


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

    def test_actual_v2_partition_two_live_engines_reconnect(self):
        import ipaddress
        from services import shared_resource_v2 as resource, shared_resource_link as resource_link
        from services import shared_resource_journal as resource_journal, shared_stock_plan as stock
        from services.shared_transfer_plan import hash_snapshot
        import threading
        import time
        from unittest.mock import patch
        from services import shared_v2_store as v2, shared_v2_link as link, shared_tls as tls, shared_v2_frame as frame
        from services.shared_independent_release import atomic_private
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            command=[os.environ["GODOT_BIN"],"--headless","--path",str(REPO/"godot"),
                     "--script","res://tests/shared_world_restore_test.gd"]
            native=os.environ.get("NEONOCEAN_SHARED_PARTITION_NATIVE")=="1"
            env={**os.environ,"NEONOCEAN_NATIVE":"1" if native else "0",
                 "NEONOCEAN_REQUIRE_NATIVE":"1" if native else "0",
                 "NEONOCEAN_SHARED_RESTORE_DIR":tmp}
            generated=subprocess.run(command,env={**env,"NEONOCEAN_SHARED_RESTORE_PHASE":"generate"},
                                     capture_output=True,text=True,timeout=120)
            self.assertEqual(generated.returncode,0,generated.stdout+generated.stderr)
            paths=[root/"source",root/"target"]
            runtimes=[root/"partition-a",root/"partition-b"]
            identity=[root/"identity-a",root/"identity-b"]
            ak,a,ap=keys.device(identity[0]);bk,b,bp=keys.device(identity[1])
            certificates=[tls.certificate(p)[3].read_text() for p in identity]
            initial=[json.loads((root/f"before-{i}.json").read_text()) for i in range(2)]
            def read(index):
                store=WorldStore(paths[index],readonly=True)
                try: return store.load()
                finally: store.close()
            def ids(data): return {c["uuid"] for c in data["world"]["creatures"]}
            uid=next(c["uuid"] for c in initial[0]["world"]["creatures"] if c["spec"]["id"]=="humpback_whale")
            for i,key in enumerate((ak,bk)):
                store=WorldStore(paths[i])
                try: store.save(initial[i])
                finally: store.close()
                v2.enroll(paths[i],key,confirmation=v2.CONFIRM)
            target_open=read(1)
            offer=v2.offer(paths[1],bk,a,uid,"7"*64,REPO,confirmation=v2.CONFIRM,bind_activation=True)
            net=ipaddress.IPv4Network("192.168.1.0/24")
            source=link.Endpoint(paths[0],identity[0],tls.Trust([certificates[1]]),offer,net,REPO,confirmation=v2.CONFIRM)
            target=link.Endpoint(paths[1],identity[1],tls.Trust([certificates[0]]),offer,net,REPO,confirmation=v2.CONFIRM)
            processes=[];listeners=[];threads=[];streams=[]
            serial=[0,0]
            release=root/"committed-release";release.mkdir(mode=0o700)
            def send(index,action):
                atomic_private(runtimes[index]/f"partition-command-{serial[index]}",action.encode())
            def advance():
                for i in range(2): send(i,"advance")
                results=[]
                for i in range(2):
                    result=runtimes[i]/f"partition-result-{serial[i]}.json"
                    deadline=time.monotonic()+25
                    while not result.exists():
                        if processes[i].poll() is not None:
                            stream_path=root/f"partition-engine-{i}.log"
                            self.fail(f"engine {i} exited ({processes[i].returncode}): {stream_path.read_text()}")

                        self.assertLess(time.monotonic(),deadline,f"engine {i} barrier timeout")
                        time.sleep(.02)
                    row=json.loads(result.read_text())
                    if native: self.assertNotEqual(row["backend"],"gdscript")
                    committed=read(i)
                    self.assertEqual(row["head"],committed["snapshotId"])
                    self.assertEqual(set(row["ids"]),ids(committed["data"]))
                    require_inventory(committed["data"])
                    serial[i]+=1;results.append(row)
                return results
            def listen(endpoint):
                listener=link.Listener(endpoint,"127.0.0.1",0)
                thread=threading.Thread(target=listener.serve,daemon=True)
                listeners.append(listener);threads.append(thread);thread.start()
                return listener
            try:
                for i in range(2):
                    runtimes[i].mkdir(mode=0o700)
                    config=root/f"partition-config-{i}.json"
                    atomic_private(config,tx.canonical({"version":2,"confirmation":v2.CONFIRM,
                        "identityRoot":str(identity[i]),"peerCertificate":certificates[1-i],"worldRoot":str(paths[i])}))
                    policy=root/f"partition-policy-{i}.json"
                    atomic_private(policy,tx.canonical({"enabled":True,"address":f"192.168.1.{i+2}","network":"192.168.1.0/24","port":47832,"certificates":[certificates[1-i]]}))
                    stream=(root/f"partition-engine-{i}.log").open("w+");streams.append(stream)
                    processes.append(subprocess.Popen(command,env={**env,"NEONOCEAN_SHARED_RESTORE_PHASE":("partition_source","partition_target")[i],
                        "NEONOCEAN_SHARED_V2_FRAME":"1","NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(config),
                        "NEONOCEAN_RUNTIME_DIR":str(runtimes[i]),"NEONOCEAN_MANAGED_RELEASE":"1",
                        "NEONOCEAN_SHARED_RESOURCE_FRAME":"1",
                        "NEONOCEAN_RELEASE_ROOT":str(release),"NEONOCEAN_SHARED_STABLE_RUNTIME":"1",
                        "NEONOCEAN_SHARED_POLICY":str(policy)},stdout=stream,stderr=subprocess.STDOUT))
                opening=advance()
                self.assertTrue(frame.enqueue(runtimes[0],{"kind":"export","offer":offer,"targetSnapshot":target_open}))
                rejected=advance()
                self.assertEqual(set(rejected[0]["ids"]),set(opening[0]["ids"]))
                self.assertEqual(source.state()["phase"],"waiting")
                with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
                    admission=listen(target)
                    target.bundle_provider=lambda:{"offer":offer,"targetSnapshot":target_open}
                    discovered=link.discover_offer(identity[0],tls.Trust([certificates[1]]),net,"127.0.0.1",admission.port)
                    self.assertEqual(discovered,offer)
                    proof=source.probe_admission("127.0.0.1",admission.port)
                    frame.publish_export_lease(runtimes[0],offer,source.scope,0,proof=proof,pins=source.pins)
                    from deployment.shared_v2_delivery import queue_provisioned_export
                    self.assertTrue(queue_provisioned_export(source,{"offer":offer,"fetchTargetSnapshot":True,
                        "peerAddress":"127.0.0.1","peerPort":admission.port},runtimes[0],{"paused":False,"revision":0}))
                    exported=advance()
                    admission.close();threads[-1].join(7)
                self.assertEqual(set(exported[0]["ids"]),set(opening[0]["ids"])-{uid})
                self.assertEqual(set(exported[1]["ids"]),set(opening[1]["ids"]))
                self.assertEqual(source.state()["phase"],"in_transit")
                with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
                    # Open then close the genuine TLS listener: the subsequent
                    # pull observes a real refused connection, not a mocked result.
                    offline=listen(source);port=offline.port
                    offline.close();threads[-1].join(7)
                    self.assertEqual(target.tick("127.0.0.1",port,frame_runtime=runtimes[1])["phase"],"waiting")
                    previous=exported
                    for _ in range(3):
                        current=advance()
                        for i in range(2):
                            self.assertGreater(current[i]["elapsed"],previous[i]["elapsed"])
                            self.assertGreater(current[i]["head"],previous[i]["head"])
                            self.assertEqual(set(current[i]["ids"]),set(exported[i]["ids"]))
                        previous=current
                    online=listen(source)
                    self.assertEqual(target.tick("127.0.0.1",online.port,frame_runtime=runtimes[1])["phase"],"waiting")
                    rejoined=advance()
                    self.assertEqual(set(rejoined[0]["ids"]),set(exported[0]["ids"]))
                    self.assertEqual(set(rejoined[1]["ids"]),set(exported[1]["ids"])|{uid})
                    self.assertEqual(target.state()["phase"],"imported")
                    # Lose the source again before acknowledgement. Both worlds
                    # must still advance; retrying the exact capsule is a no-op.
                    online.close();threads[-1].join(7)
                    self.assertTrue(frame.enqueue(runtimes[1],{"kind":"import","capsule":source.state()["capsule"]}))
                    replay=advance()
                    self.assertEqual(replay[1]["revision"],rejoined[1]["revision"])
                    self.assertEqual(set(replay[1]["ids"]),set(rejoined[1]["ids"]))
                    target_listener=listen(target)
                    self.assertEqual(source.tick("127.0.0.1",target_listener.port)["phase"],"delivered")
                    final=advance()
                    for i in range(2):
                        self.assertGreater(final[i]["elapsed"],replay[i]["elapsed"])
                        self.assertEqual(set(final[i]["ids"]),set(replay[i]["ids"]))
                    self.assertFalse(set(final[0]["ids"])&set(final[1]["ids"]))
                    # A fresh signed return offer references the original
                    # committed escrow. Reverse roles on the same two running
                    # engines; no restoration of a stale original snapshot.
                    return_open=read(0)
                    returned_offer=v2.return_offer(paths[0],ak,b,uid,"8"*64,REPO,confirmation=v2.CONFIRM,bind_activation=True)
                    returning_source=link.Endpoint(paths[1],identity[1],tls.Trust([certificates[0]]),returned_offer,net,REPO,confirmation=v2.CONFIRM)
                    returning_target=link.Endpoint(paths[0],identity[0],tls.Trust([certificates[1]]),returned_offer,net,REPO,confirmation=v2.CONFIRM)
                    return_admission=listen(returning_target)
                    proof=returning_source.probe_admission("127.0.0.1",return_admission.port)
                    frame.publish_export_lease(runtimes[1],returned_offer,returning_source.scope,0,proof=proof,pins=returning_source.pins)
                    self.assertTrue(frame.enqueue(runtimes[1],{"kind":"export","offer":returned_offer,"targetSnapshot":return_open}))
                    away=advance()
                    return_admission.close();threads[-1].join(7)
                    self.assertNotIn(uid,away[0]["ids"])
                    self.assertNotIn(uid,away[1]["ids"])
                    self.assertEqual(returning_source.state()["phase"],"in_transit")
                    returning_listener=listen(returning_source)
                    self.assertEqual(returning_target.tick("127.0.0.1",returning_listener.port,frame_runtime=runtimes[0])["phase"],"waiting")
                    home=advance()
                    self.assertEqual(set(home[0]["ids"]),set(opening[0]["ids"]))
                    self.assertEqual(set(home[1]["ids"]),set(opening[1]["ids"]))
                    for i in range(2):
                        self.assertGreater(home[i]["elapsed"],away[i]["elapsed"])
                    # Old first-generation capsule remains harmless after return.
                    self.assertTrue(frame.enqueue(runtimes[1],{"kind":"import","capsule":source.state()["capsule"]}))
                    old_replay=advance()
                    self.assertEqual(old_replay[1]["revision"],home[1]["revision"])
                    self.assertEqual(set(old_replay[1]["ids"]),set(home[1]["ids"]))
                    receipt_listener=listen(returning_target)
                    self.assertEqual(returning_source.tick("127.0.0.1",receipt_listener.port)["phase"],"delivered")
                    # Keep the SAME two native engines running. Transfer actual
                    # water-column resources via TLS and the frame mailbox, not
                    # an offline Python write or detached engine reconstruction.
                    left,right=read(0),read(1)
                    scopes=[]
                    for path in paths:
                        store=WorldStore(path,readonly=True)
                        try: scopes.append(v2.guard(path,store.db)["scope"])
                        finally: store.close()
                    rows=[]
                    for char,kind in zip("abc",stock.TRANSPORT):
                        amount=min(.25,left["data"]["balance"]["stocks"][kind]/4,
                                   (stock.LIMIT-right["data"]["balance"]["stocks"][kind])/4)
                        self.assertGreaterEqual(amount,.001)
                        rows.append({"id":char*64,"stock":kind,"amount":amount})
                    offered=resource.offer(right,REPO,bk,source.pins,source=a,
                        source_scope=scopes[0],target_scope=scopes[1],activation=v2.target_activation(paths[1]),
                        id="9"*64,kind="stock",rows=rows,source_index=0)
                    donor=resource_link.Endpoint(paths[0],identity[0],tls.Trust([certificates[1]]),
                        offered,net,REPO,confirmation=v2.CONFIRM,policy_guard=lambda:True)
                    receiver=resource_link.Endpoint(paths[1],identity[1],tls.Trust([certificates[0]]),
                        offered,net,REPO,confirmation=v2.CONFIRM,policy_guard=lambda:True)

                    def committed_transition(index,transition,sign):
                        # Inspect the exact before/after SQLite snapshots
                        # named by the signed frame proof. Ordinary ecological
                        # ticks before or after this frame are not charged to it.
                        store=WorldStore(paths[index],readonly=True)
                        try:
                            data=[]
                            for sid in (transition["head"],transition["head"]+1):
                                row=store.db.execute("SELECT payload FROM snapshots WHERE id=?",(sid,)).fetchone()
                                self.assertIsNotNone(row)
                                data.append(json.loads(row[0]))
                        finally: store.close()
                        old,new=data
                        self.assertEqual(hash_snapshot(old),transition["before"])
                        self.assertEqual(hash_snapshot(new),transition["after"])
                        for r in rows:
                            k=r["stock"]
                            self.assertAlmostEqual(new["balance"]["stocks"][k]-old["balance"]["stocks"][k],sign*r["amount"],places=6)
                        mass=sum(r["amount"] for r in rows)
                        self.assertAlmostEqual(new["balance"]["sixPoolGate"]["current"]-old["balance"]["sixPoolGate"]["current"],sign*mass,places=6)
                        self.assertEqual(old["world"],new["world"])
                        require_inventory(old);require_inventory(new)

                    resource_admission=listen(receiver)
                    self.assertTrue(resource_link.tick(donor,"127.0.0.1",resource_admission.port,runtimes[0]))
                    debited=advance()
                    state=donor.state()
                    self.assertEqual(state["phase"],"in_transit")
                    self.assertEqual(receiver.state()["phase"],"waiting")
                    self.assertGreater(debited[0]["revision"],old_replay[0]["revision"])
                    debit=state["debit"]
                    committed_transition(0,debit["body"]["transition"],-1)
                    resource_admission.close();threads[-1].join(7)
                    offline=listen(donor);offline_port=offline.port
                    offline.close();threads[-1].join(7)
                    with self.assertRaises(OSError):
                        resource_link.tick(receiver,"127.0.0.1",offline_port,runtimes[1])
                    partitioned=advance()
                    self.assertEqual(donor.state(),state)
                    self.assertEqual(receiver.state()["phase"],"waiting")
                    for i in range(2):
                        self.assertGreater(partitioned[i]["elapsed"],debited[i]["elapsed"])
                        self.assertEqual(set(partitioned[i]["ids"]),set(debited[i]["ids"]))
                    resource_source=listen(donor)
                    self.assertTrue(resource_link.tick(receiver,"127.0.0.1",resource_source.port,runtimes[1]))
                    credited=advance()
                    state_target=receiver.state()
                    self.assertEqual(state_target["phase"],"credited")
                    self.assertGreater(credited[1]["revision"],partitioned[1]["revision"])
                    committed_transition(1,state_target["receipt"]["body"]["transition"],1)
                    self.assertTrue(frame.enqueue(runtimes[1],{"kind":"resource_credit","debit":debit}))
                    repeated=advance()
                    self.assertEqual(repeated[1]["revision"],credited[1]["revision"])
                    self.assertEqual(receiver.state(),state_target)
                    target_online=listen(receiver)
                    self.assertTrue(resource_link.tick(donor,"127.0.0.1",target_online.port,runtimes[0]))
                    settled=advance()
                    self.assertEqual(donor.state()["phase"],"settled")
                    receiver.confirm_settled("127.0.0.1",resource_source.port)
                    for i in range(2):
                        self.assertEqual(set(settled[i]["ids"]),set(opening[i]["ids"]))
                        self.assertGreater(settled[i]["elapsed"],repeated[i]["elapsed"])
                        store=WorldStore(paths[i],readonly=True)
                        try:
                            self.assertIsNotNone(resource_journal.existing(store.db,
                                ("resource_settle","resource_credit")[i],offered["body"]["id"]))
                            self.assertTrue(v2.guard(paths[i],store.db))
                        finally: store.close()
                for i in range(2): send(i,"stop")
                for p in processes: self.assertEqual(p.wait(timeout=10),0)
            finally:
                for listener in listeners: listener.close()
                for thread in threads: thread.join(7)
                for p in processes:
                    if p.poll() is None: p.kill()
                    p.wait(timeout=10)
                for stream in streams:
                    stream.seek(0)
                    print(stream.read())
                    stream.close()


    @unittest.skipUnless(os.environ.get("NEONOCEAN_SHARED_PARTITION_NATIVE")=="1","actual native engine required")
    def test_actual_pursuit_native_capture_restore(self):
        self.pursuit_native_capture_restore("seal")

    @unittest.skipUnless(os.environ.get("NEONOCEAN_SHARED_PARTITION_NATIVE")=="1","actual native engine required")
    def test_actual_pursuit_native_capture_restore_gray_seal(self):
        self.pursuit_native_capture_restore("gray_seal")

    def pursuit_native_capture_restore(self,prey_species):
        from services import shared_v2_store as v2
        from services import shared_boundary_encounter as encounter
        import time
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def run(phase):
                result=subprocess.run([os.environ["GODOT_BIN"],"--headless","--path",str(REPO/"godot"),
                    "--script","res://tests/shared_world_restore_test.gd"],
                    env={**os.environ,"NEONOCEAN_NATIVE":"1","NEONOCEAN_REQUIRE_NATIVE":"1",
                         "NEONOCEAN_SHARED_RESTORE_DIR":tmp,"NEONOCEAN_SHARED_RESTORE_PHASE":phase,
                         "NEONOCEAN_SHARED_PURSUIT_PREY":prey_species},
                    stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
                self.assertEqual(result.returncode,0,result.stdout)
                self.assertNotIn("SCRIPT ERROR",result.stdout)
                self.assertNotIn("ERROR:",result.stdout)
            def read(path):
                store=WorldStore(path,readonly=True)
                try: return store.load()
                finally: store.close()
            run("generate_pursuit")
            paths=[root/"source",root/"target"]
            devices=[keys.device(root/f"pursuit-owner-{i}") for i in range(2)]
            pins={owner:pub for _,owner,pub in devices}
            ids=[json.loads((root/f"pursuit-{i}.json").read_text())["uuid"] for i in range(2)]
            stamp=time.time()
            for i,path in enumerate(paths):
                data=json.loads((root/f"before-{i}.json").read_text())
                require_inventory(data)
                store=WorldStore(path)
                try: store.save(data,now=stamp)
                finally: store.close()
                v2.enroll(path,devices[i][0],confirmation=v2.CONFIRM)
            before=[read(path) for path in paths]
            self.assertIsNotNone(encounter.pursuit_target(*before,ids[0],REPO,side="left",now=stamp+1))
            selected=v2.select_offer(paths[1],devices[1][0],devices[0][1],before[0],"9"*64,REPO,
                confirmation=v2.CONFIRM,now=stamp+1,entry_side="left",pursuit_only=True)
            self.assertIsNotNone(selected)
            offered=selected["offer"]
            actor=offered["body"]["subject"];prey=offered["body"]["pursuitTarget"]
            old_prey=next(c for c in before[1]["data"]["world"]["creatures"] if c["uuid"]==prey)
            self.assertEqual(old_prey["spec"]["id"],prey_species)
            self.assertEqual([read(path) for path in paths],before)
            capsule=v2.export(paths[0],devices[0][0],pins,offered,selected["targetSnapshot"],REPO,
                confirmation=v2.CONFIRM,now=stamp+1)
            receipt=v2.import_resident(paths[1],devices[1][0],pins,capsule,REPO,
                confirmation=v2.CONFIRM,now=stamp+2)
            arrived=[read(path) for path in paths]
            self.assertEqual(v2.import_resident(paths[1],devices[1][0],pins,capsule,REPO,
                confirmation=v2.CONFIRM,now=stamp+3),receipt)
            self.assertEqual([read(path) for path in paths],arrived)
            self.assertEqual(next(c for c in arrived[1]["data"]["world"]["creatures"] if c["uuid"]==prey),old_prey)
            moved=sum(capsule["body"]["mass"].values())
            for i,sign in ((0,-1),(1,1)):
                require_inventory(arrived[i]["data"])
                self.assertAlmostEqual(arrived[i]["data"]["balance"]["sixPoolGate"]["current"]-
                    before[i]["data"]["balance"]["sixPoolGate"]["current"],sign*moved,places=6)
            # Exercise ordinary native injury and atomic predation after
            # ownership transfer, using explicit contact/health fixtures.
            (root/"pursuit-capture.json").write_text(json.dumps({"actor":actor,"prey":prey}))
            run("pursuit_capture")
            result=json.loads((root/"pursuit-capture-result.json").read_text())
            self.assertGreater(result["injured"],0)
            self.assertLess(result["injured"],100)
            injury=json.loads((root/"pursuit-injury.json").read_text())
            self.assertEqual(injury["health"],result["injured"])
            self.assertGreater(injury["history"]["damage"]["predation"],0)
            self.assertGreater(injury["head"],arrived[1]["snapshotId"])
            self.assertGreater(result["head"],injury["head"])
            captured=read(paths[1]);require_inventory(captured["data"])
            self.assertEqual(captured["snapshotId"],result["head"])
            terminal=captured["data"]["life"]["lineage"][prey]
            self.assertEqual(terminal["death_cause"],"predation")
            self.assertGreaterEqual(terminal["health_history"]["damage"]["predation"],injury["history"]["damage"]["predation"])
            self.assertEqual(captured["data"]["life"]["deaths"],arrived[1]["data"]["life"]["deaths"]+1)
            self.assertNotIn(prey,{c["uuid"] for c in captured["data"]["world"]["creatures"]})
            self.assertAlmostEqual(captured["data"]["balance"]["sixPoolGate"]["current"],arrived[1]["data"]["balance"]["sixPoolGate"]["current"],places=6)
            self.assertEqual(read(paths[0]),arrived[0])
            run("resume")
            for i,path in enumerate(paths):
                current=read(path)
                require_inventory(current["data"])
                self.assertGreater(current["snapshotId"],arrived[i]["snapshotId"])
                self.assertGreater(current["data"]["world"]["elapsed"],arrived[i]["data"]["world"]["elapsed"])
                residents=[c for c in current["data"]["world"]["creatures"] if c["uuid"]==actor]
                self.assertEqual(len(residents),i)
                if i: self.assertEqual(residents[0]["spec"]["id"],"orca")
