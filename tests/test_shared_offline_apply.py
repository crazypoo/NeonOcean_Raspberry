import sqlite3
import tempfile
import unittest
from pathlib import Path
from services import shared_offline_apply as apply, shared_world_fence as fence
from services import shared_transfer_plan as planner, shared_transaction as tx, shared_identity as keys
from services.world_store import WorldStore
from services.worlds import Worlds
from deployment.software_release import require_no_shared_reservation
from test_shared_transfer_lab import data, REPO, UID

class SharedOfflineApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.source=self.root/"source"
        self.target=self.root/"target"
        self.ak,self.a,ap=keys.device(self.root/"identity-a")
        self.bk,self.b,bp=keys.device(self.root/"identity-b")
        self.pins={self.a:ap,self.b:bp}
        self.id="5"*64
        self.confirm=apply.CONFIRM
        self.snapshots=[]
        for path,populated in ((self.source,True),(self.target,False)):
            store=WorldStore(path)
            try:
                store.save(data(populated),now=1000)
                self.snapshots.append(store.load())
            finally: store.close()
        self.plan=planner.plan(*self.snapshots,UID,REPO,source_owner=self.a,target_owner=self.b,
            source_epoch=fence.maintenance_epoch(Worlds(self.source).context(),self.a),
            target_epoch=fence.maintenance_epoch(Worlds(self.target).context(),self.b),
            request_id=self.id,now=1001)
        self.assertTrue(self.plan["candidate"],self.plan.get("reasons"))
        self.value=self.plan["intent"]
        self.prepare=keys.sign(self.ak,tx.transcript(self.value,"prepare")).hex()
    def stage(self):
        for path,owner in ((self.source,self.a),(self.target,self.b)):
            fence.reserve_active(path,self.value,self.plan["manifest"],self.prepare,self.pins,owner)
        a=apply.stage(self.source,*self.snapshots,self.value,self.prepare,self.pins,self.ak,REPO,confirm=self.confirm,now=1001)
        b=apply.stage(self.target,*self.snapshots,self.value,self.prepare,self.pins,self.bk,REPO,confirm=self.confirm,now=1001)
        self.assertTrue(a["quarantined"])
        return b["prepared"]
    def run_apply(self,root,key,proof):
        return apply.apply(root,self.id,key,self.pins,proof,confirm=self.confirm)
    def inspect(self,root,key):
        return apply.inspect(root,self.id,key,self.pins,confirm=self.confirm)
    def read(self,path):
        store=WorldStore(path,readonly=True)
        try: return store.load()
        finally: store.close()
    def test_worldstore_transfer_and_replay(self):
        prepared=self.stage()
        self.assertEqual(self.inspect(self.target,self.bk)["prepared"],prepared)
        # Lab-domain signatures must not be accepted by the official executor.
        fake=keys.sign(self.ak,tx.transcript(self.value,"exported")).hex()
        with self.assertRaises(ValueError): self.run_apply(self.target,self.bk,fake)
        out=self.run_apply(self.source,self.ak,prepared)
        self.assertEqual(out,self.run_apply(self.source,self.ak,prepared))
        self.assertEqual(self.read(self.source)["data"]["world"]["creatures"],[])
        self.assertEqual(self.read(self.target)["data"]["world"]["creatures"],[])
        inc=self.run_apply(self.target,self.bk,out["receipt"])
        self.assertEqual(inc,self.run_apply(self.target,self.bk,out["receipt"]))
        self.assertEqual(self.read(self.target)["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(planner.totals(self.read(self.target)["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(self.inspect(self.source,self.ak)["phase"],"exported")
        self.assertEqual(self.inspect(self.target,self.bk)["peerReceipt"],out["receipt"])
        for path in (self.source,self.target):
            with self.assertRaisesRegex(ValueError,"seal active"): fence.require_startable(path)
            with self.assertRaisesRegex(ValueError,"seal active"): fence.cancel_active(path,self.id)
            with self.assertRaisesRegex(ValueError,"seal active"): require_no_shared_reservation(path/"world.sqlite3")
    def test_settlement_requires_both_applied_receipts_and_retains_quarantine(self):
        from services import shared_settlement as settlement
        prepared=self.stage()
        source_root=self.root/"authority-a";target_root=self.root/"authority-b"
        with self.assertRaises(ValueError):
            apply.settle(self.source,self.id,self.ak,self.pins,source_root,confirm=self.confirm,imported=prepared)
        out=self.run_apply(self.source,self.ak,prepared)
        with self.assertRaises(ValueError):
            apply.settle(self.source,self.id,self.ak,self.pins,source_root,confirm=self.confirm,imported=prepared)
        inc=self.run_apply(self.target,self.bk,out["receipt"])
        source=apply.settle(self.source,self.id,self.ak,self.pins,source_root,confirm=self.confirm,imported=inc["receipt"])
        self.assertFalse(source["resumeAllowed"])
        self.assertEqual(source,apply.settle(self.source,self.id,self.ak,self.pins,source_root,confirm=self.confirm,imported=inc["receipt"]))
        target=apply.settle(self.target,self.id,self.bk,self.pins,target_root,confirm=self.confirm,acknowledgement=source["acknowledgement"])
        self.assertEqual(target["sequence"],1)
        self.assertFalse(target["resumeAllowed"])
        for root,owner,path in ((source_root,self.a,self.source),(target_root,self.b,self.target)):
            rows,_=settlement.read_chain(root,owner,self.pins)
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["body"]["intent"],self.value)
            with self.assertRaisesRegex(ValueError,"seal active"): fence.require_startable(path)
        with self.assertRaises(ValueError):
            apply.settle(self.source,self.id,self.ak,self.pins,self.source/"bad",confirm=self.confirm,imported=inc["receipt"])
        # Modified local evidence cannot pass the local signature check.
        from services.shared_transaction import canonical
        path=source_root/"record-00000001.json"
        record=settlement.private_read(path)
        record["record"]["head"]+=1
        path.write_bytes(canonical(record))
        with self.assertRaises(ValueError): settlement.read_chain(source_root,self.a,self.pins)

    def test_fault_rolls_back_snapshot_receipt_and_floor(self):
        prepared=self.stage()
        with sqlite3.connect(self.source/"world.sqlite3") as db:
            db.execute("CREATE TRIGGER fail_apply BEFORE UPDATE ON "+apply.TABLE+
                       " WHEN NEW.phase='exported' BEGIN SELECT RAISE(ABORT,'fault'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.run_apply(self.source,self.ak,prepared)
        self.assertEqual(self.inspect(self.source,self.ak)["phase"],"staged")
        self.assertEqual(self.read(self.source),self.snapshots[0])
        with sqlite3.connect(self.source/"world.sqlite3") as db:
            self.assertIsNone(db.execute("SELECT value FROM metadata WHERE key='migration_floor'").fetchone())
            db.execute("DROP TRIGGER fail_apply")
        self.assertEqual(self.run_apply(self.source,self.ak,prepared)["phase"],"exported")
    def test_old_database_without_marker_still_cannot_start(self):
        old=self.root/"before.sqlite3"
        store=WorldStore(self.source)
        try: store.backup(old)
        finally: store.close()
        self.stage()
        # Restore old SQLite bytes into a separate disposable location
        # carrying the retained external seal. Not a production restore.
        mirror=self.root/"mirror"
        mirror.mkdir()
        import shutil
        shutil.copyfile(old,mirror/"world.sqlite3")
        shutil.copyfile(self.source/fence.SEAL,mirror/fence.SEAL)
        with self.assertRaisesRegex(ValueError,"seal active"): fence.require_startable(mirror)
        store=WorldStore(mirror)
        try:
            self.assertIsNone(fence.read(store.db))
            with self.assertRaisesRegex(ValueError,"seal active"): store.save(data(True))
        finally: store.close()

    def test_committed_stage_replays_same_receipt_without_world_write(self):
        prepared=self.stage()
        for path,key,role,receipt in ((self.source,self.ak,"source",None),(self.target,self.bk,"target",prepared)):
            before=self.read(path)
            seal=(path/fence.SEAL).read_bytes()
            result=apply.stage(path,*self.snapshots,self.value,self.prepare,self.pins,key,REPO,confirm=self.confirm,now=1001)
            self.assertEqual(result,{"role":role,"state":"staged","prepared":receipt,"quarantined":True})
            self.assertEqual(self.read(path),before)
            self.assertEqual((path/fence.SEAL).read_bytes(),seal)
        out=self.run_apply(self.source,self.ak,prepared)
        with self.assertRaises(ValueError):
            apply.stage(self.source,*self.snapshots,self.value,self.prepare,self.pins,self.ak,REPO,confirm=self.confirm,now=1001)
        self.assertEqual(self.inspect(self.source,self.ak)["receipt"],out["receipt"])

    def test_seal_without_stage_fails_closed_even_with_exact_old_head(self):
        from unittest.mock import patch
        fence.reserve_active(self.source,self.value,self.plan["manifest"],self.prepare,self.pins,self.a)
        # Inject failure after the durable seal, before the stage row commits.
        original=apply.seal_create
        def interrupt(root,marker):
            original(root,marker)
            raise RuntimeError("simulated interruption after seal")
        with patch.object(apply,"seal_create",side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError,"simulated interruption"):
                apply.stage(self.source,*self.snapshots,self.value,self.prepare,self.pins,self.ak,REPO,confirm=self.confirm,now=1001)
        seal=(self.source/fence.SEAL).read_bytes()
        self.assertEqual(self.read(self.source),self.snapshots[0])
        with self.assertRaisesRegex(ValueError,"sealed stage missing"):
            apply.stage(self.source,*self.snapshots,self.value,self.prepare,self.pins,self.ak,REPO,confirm=self.confirm,now=1001)
        self.assertEqual((self.source/fence.SEAL).read_bytes(),seal)
        with self.assertRaisesRegex(ValueError,"seal active"):
            fence.require_startable(self.source)

    def test_stage_replay_rejects_lost_database_row_and_missing_seal(self):
        self.stage()
        with sqlite3.connect(self.source/"world.sqlite3") as db:
            db.execute("DELETE FROM "+apply.TABLE+" WHERE id=?",(self.id,))
        with self.assertRaisesRegex(ValueError,"sealed stage missing"):
            apply.stage(self.source,*self.snapshots,self.value,self.prepare,self.pins,self.ak,REPO,confirm=self.confirm,now=1001)
        (self.target/fence.SEAL).unlink()
        with self.assertRaisesRegex(ValueError,"stage evidence without seal"):
            apply.stage(self.target,*self.snapshots,self.value,self.prepare,self.pins,self.bk,REPO,confirm=self.confirm,now=1001)
