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
            exported=apply.apply(paths[0],value["id"],ak,pins,staged["prepared"],confirm=apply.CONFIRM)
            imported=apply.apply(paths[1],value["id"],bk,pins,exported["receipt"],confirm=apply.CONFIRM)
            self.assertEqual(imported,apply.apply(paths[1],value["id"],bk,pins,exported["receipt"],confirm=apply.CONFIRM))
            for i,path in enumerate(paths):
                store=WorldStore(path,readonly=True)
                try: after=store.load()["data"]
                finally: store.close()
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

            # Release only after both authoritative terminal receipts.
            # Keep original seals, external holds and DB history.
            from services import shared_independent_release as release
            permits=[]
            for path,key,proof in ((paths[0],ak,imported["receipt"]),(paths[1],bk,exported["receipt"])):
                permits.append(release.release(path,value["id"],key,pins,proof,confirm=apply.CONFIRM))
                self.assertEqual(fence.require_startable(path,independent_release=True),permits[-1])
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
