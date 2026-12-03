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


    def test_terminal_abort_before_debit_is_idempotent_and_blocks_apply(self):
        prepared=self.stage()
        with self.assertRaises(ValueError):
            apply.abort(self.target,self.id,self.bk,self.pins,confirm=self.confirm,source_abort=prepared)
        aborted=apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
        self.assertEqual(aborted["phase"],"aborted")
        self.assertEqual(aborted,apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm))
        self.assertEqual(self.inspect(self.source,self.ak)["receipt"],aborted["receipt"])
        target=apply.abort(self.target,self.id,self.bk,self.pins,confirm=self.confirm,source_abort=aborted["receipt"])
        self.assertEqual(target["phase"],"abort_acknowledged")
        self.assertEqual(target,apply.abort(self.target,self.id,self.bk,self.pins,confirm=self.confirm,source_abort=aborted["receipt"]))
        self.assertEqual(self.inspect(self.target,self.bk)["peerReceipt"],aborted["receipt"])
        with self.assertRaises(ValueError): self.run_apply(self.source,self.ak,prepared)
        with self.assertRaises(ValueError): self.run_apply(self.target,self.bk,aborted["receipt"])
        for root,key,original in ((self.source,self.ak,self.snapshots[0]),(self.target,self.bk,self.snapshots[1])):
            self.assertEqual(self.read(root),original)
            with self.assertRaises(ValueError):
                apply.stage(root,*self.snapshots,self.value,self.prepare,self.pins,key,REPO,confirm=self.confirm,now=1001)
            with self.assertRaisesRegex(ValueError,"seal active"): fence.require_startable(root)
        self.assertFalse(target["resumeAllowed"])

    def test_abort_decision_survives_sqlite_write_fault(self):
        prepared=self.stage()
        with sqlite3.connect(self.source/"world.sqlite3") as db:
            db.execute("CREATE TRIGGER fail_abort BEFORE UPDATE ON "+apply.TABLE+
                       " WHEN NEW.phase='aborted' BEGIN SELECT RAISE(ABORT,'fault'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
        self.assertEqual(self.inspect(self.source,self.ak)["phase"],"staged")
        self.assertEqual(self.read(self.source),self.snapshots[0])
        with sqlite3.connect(self.source/"world.sqlite3") as db:
            db.execute("DROP TRIGGER fail_abort")
        self.assertEqual(self.inspect(self.source,self.ak)["retainedDecision"],"aborted")
        with self.assertRaisesRegex(ValueError,"immutable conflict"):
            self.run_apply(self.source,self.ak,prepared)
        result=apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
        self.assertEqual(result["phase"],"aborted")
        self.assertEqual(self.read(self.source),self.snapshots[0])

    def test_abort_rejected_after_export(self):
        prepared=self.stage()
        exported=self.run_apply(self.source,self.ak,prepared)
        with self.assertRaisesRegex(ValueError,"abort after ownership transfer"):
            apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
        self.assertEqual(self.run_apply(self.target,self.bk,exported["receipt"])["phase"],"imported")

    def test_migration_evidence_blocks_cancel_restore_and_ota_without_seal(self):
        self.stage()
        (self.source/fence.SEAL).unlink()
        for action in (lambda:fence.cancel_active(self.source,self.id),
                       lambda:fence.reserve_active(self.source,self.value,self.plan["manifest"],self.prepare,self.pins,self.a),
                       lambda:fence.require_startable(self.source),
                       lambda:require_no_shared_reservation(self.source/"world.sqlite3")):
            with self.assertRaisesRegex(ValueError,"migration evidence active"): action()
        # The migration evidence itself is a durable independent barrier,
        # even when the normal maintenance marker is also missing.
        with sqlite3.connect(self.source/"world.sqlite3") as db:
            db.execute("DELETE FROM metadata WHERE key=?",(fence.KEY,))
        with self.assertRaisesRegex(ValueError,"migration evidence active"): fence.require_startable(self.source)
        with self.assertRaisesRegex(ValueError,"migration evidence active"):
            require_no_shared_reservation(self.source/"world.sqlite3")
        store=WorldStore(self.source)
        try:
            for action in (lambda:store.save(self.snapshots[0]["data"]),store.reset):
                with self.assertRaisesRegex(ValueError,"migration evidence active"): action()
            self.assertEqual(store.load(),self.snapshots[0])
        finally: store.close()


    def test_external_export_decision_survives_staged_sqlite_rollback(self):
        prepared=self.stage()
        saved=self.root/"staged.sqlite3"
        store=WorldStore(self.source)
        try: store.backup(saved)
        finally: store.close()
        exported=self.run_apply(self.source,self.ak,prepared)
        imported=self.run_apply(self.target,self.bk,exported["receipt"])
        # Restore only the world DB into its disposable test location.
        # The independent device identity authority and seals are retained.
        with sqlite3.connect(saved) as old, sqlite3.connect(self.source/"world.sqlite3") as db:
            old.backup(db)
        state=self.inspect(self.source,self.ak)
        self.assertEqual(state["phase"],"staged")
        self.assertEqual(state["retainedDecision"],"exported")
        with self.assertRaisesRegex(ValueError,"immutable conflict"):
            apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
        retry=self.run_apply(self.source,self.ak,prepared)
        self.assertEqual(retry["receipt"],exported["receipt"])
        self.assertEqual(self.read(self.source)["data"]["world"]["creatures"],[])
        self.assertEqual(self.read(self.target)["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(imported,self.run_apply(self.target,self.bk,retry["receipt"]))
        with self.assertRaisesRegex(ValueError,"seal active"):
            fence.require_startable(self.source)

    def test_retained_claim_rejects_second_intent_for_same_subject(self):
        from services import shared_migration_authority as authority
        self.stage()
        changed=dict(self.value,id="9"*64)
        proof=keys.sign(self.ak,tx.transcript(changed,"prepare")).hex()
        with self.assertRaisesRegex(ValueError,"immutable conflict"):
            authority.claim(self.source,changed,self.ak,proof,self.pins)
        self.assertIsNone(self.inspect(self.source,self.ak)["retainedDecision"])

    def test_external_abort_decision_survives_staged_sqlite_rollback(self):
        prepared=self.stage()
        saved=self.root/"staged-abort.sqlite3"
        store=WorldStore(self.source)
        try: store.backup(saved)
        finally: store.close()
        aborted=apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
        target=apply.abort(self.target,self.id,self.bk,self.pins,confirm=self.confirm,source_abort=aborted["receipt"])
        with sqlite3.connect(saved) as old, sqlite3.connect(self.source/"world.sqlite3") as db:
            old.backup(db)
        self.assertEqual(self.inspect(self.source,self.ak)["retainedDecision"],"aborted")
        with self.assertRaisesRegex(ValueError,"immutable conflict"):
            self.run_apply(self.source,self.ak,prepared)
        self.assertEqual(aborted,apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm))
        self.assertEqual(target,apply.abort(self.target,self.id,self.bk,self.pins,confirm=self.confirm,source_abort=aborted["receipt"]))
        self.assertEqual(self.read(self.source),self.snapshots[0])
        self.assertEqual(self.read(self.target),self.snapshots[1])


    def test_external_hold_blocks_restored_pretransaction_world_master(self):
        from deployment.software_release import shared_external_fence
        from services import shared_runtime
        import shutil
        before=self.root/"pretransaction.sqlite3"
        store=WorldStore(self.source)
        try: store.backup(before)
        finally: store.close()
        prepared=self.stage()
        exported=self.run_apply(self.source,self.ak,prepared)
        self.run_apply(self.target,self.bk,exported["receipt"])
        hold=shared_external_fence(self.source)
        self.assertTrue(hold.is_file())
        self.assertNotIn(self.source.resolve(),hold.parents)
        # Roll back the ENTIRE disposable master, including SQLite,
        # seal, metadata, history and any intra-master marker.
        shutil.rmtree(self.source)
        self.source.mkdir()
        shutil.copyfile(before,self.source/"world.sqlite3")
        self.assertEqual(self.read(self.source),self.snapshots[0])
        for action in (lambda:fence.require_startable(self.source),
                       lambda:require_no_shared_reservation(self.source/"world.sqlite3"),
                       lambda:shared_runtime.active(self.source,REPO,now=1001),
                       lambda:Worlds(self.source).durable_head("legacy")):
            with self.assertRaisesRegex(ValueError,"retained external quarantine"): action()
        store=WorldStore(self.source)
        try:
            for action in (lambda:store.save(self.snapshots[0]["data"]),store.reset):
                with self.assertRaisesRegex(ValueError,"retained external quarantine"): action()
        finally: store.close()
        self.assertEqual(self.read(self.target)["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(self.read(self.source),self.snapshots[0])

    def test_external_hold_corruption_rejects_execution(self):
        from deployment.software_release import shared_external_fence
        prepared=self.stage()
        path=shared_external_fence(self.source)
        path.write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,"external quarantine evidence mismatch"):
            self.run_apply(self.source,self.ak,prepared)
        self.assertEqual(self.read(self.source),self.snapshots[0])
        with self.assertRaisesRegex(ValueError,"seal active"):
            fence.require_startable(self.source)

    def test_instance_hold_is_outside_master_and_partial_directory_blocks(self):
        from deployment.software_release import shared_external_fence
        instance=self.root/"multi"/"instances"/"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"/"world"
        instance.mkdir(parents=True)
        marker=shared_external_fence(instance)
        self.assertEqual(marker.parent.parent,self.root)
        self.assertNotEqual(marker,shared_external_fence(self.root/"multi"))
        marker.parent.mkdir(mode=0o700)
        # No SQLite, no seal, and no completed hold file: interruption
        # still blocks launch of the instance without blocking legacy.
        with self.assertRaisesRegex(ValueError,"retained external quarantine"):
            fence.require_startable(instance)
        with self.assertRaisesRegex(ValueError,"retained external quarantine"):
            require_no_shared_reservation(instance/"world.sqlite3")
        fence.require_startable(self.root/"multi")
        marker.parent.rmdir()
        marker.parent.symlink_to(self.root/"missing")
        with self.assertRaisesRegex(ValueError,"invalid external quarantine"):
            fence.require_startable(instance)


    def test_bilateral_release_retains_anchor_and_allows_only_current_engine_saves(self):
        from services import shared_independent_release as release
        from services.world_store import RETAIN
        prepared=self.stage()
        with self.assertRaises(ValueError):
            release.release(self.source,self.id,self.ak,self.pins,prepared,confirm=self.confirm)
        out=self.run_apply(self.source,self.ak,prepared)
        inc=self.run_apply(self.target,self.bk,out["receipt"])
        for path,key,proof in ((self.source,self.ak,inc["receipt"]),(self.target,self.bk,out["receipt"])):
            store=WorldStore(path)
            before=self.read(path)
            try:
                saved=self.root/(path.name+"-unreleased.sqlite3")
                store.backup(saved)
                permit=release.release(path,self.id,key,self.pins,proof,confirm=self.confirm)
                self.assertEqual(permit["head"],before["snapshotId"])
                self.assertEqual(permit,fence.require_startable(path,independent_release=True))
                with self.assertRaises(ValueError): fence.require_startable(path)
                with self.assertRaises(ValueError): require_no_shared_reservation(path/"world.sqlite3")
                with self.assertRaises(ValueError): store.reset()
                with self.assertRaises(ValueError): store.restore(saved)
                with self.assertRaises(ValueError): store.save(before["data"])
                head=before["snapshotId"]
                for _ in range(RETAIN+2):
                    head=store.save(before["data"],expected_head=head)
                self.assertEqual(store.load()["snapshotId"],head)
                count=store.db.execute("SELECT count(*) FROM observe_migration_history").fetchone()[0]
                if path==self.source:
                    self.assertEqual(self.run_apply(path,key,prepared),out)
                else:
                    self.assertEqual(self.run_apply(path,key,out["receipt"]),inc)
                self.assertEqual(store.load()["snapshotId"],head)
                self.assertEqual(store.db.execute("SELECT count(*) FROM observe_migration_history").fetchone()[0],count)
                self.assertFalse(self.inspect(path,key)["quarantined"])
                self.assertEqual(self.inspect(path,key)["head"],permit["head"])
                self.assertEqual(permit,release.release(path,self.id,key,self.pins,proof,confirm=self.confirm))
                self.assertEqual(permit,fence.require_startable(path,independent_release=True))
                self.assertIsNotNone(store.db.execute("SELECT id FROM snapshots WHERE id=?",(permit["head"],)).fetchone())
                with self.assertRaises(ValueError): store.save(before["data"],expected_head=before["snapshotId"])
                if path==self.source:
                    with self.assertRaisesRegex(ValueError,"exported resident cannot return"):
                        store.save(self.snapshots[0]["data"],expected_head=head)
            finally: store.close()
            # Replacing the database with its pre-release backup cannot use
            # the retained external permission to restart an older branch.
            with sqlite3.connect(saved) as old,sqlite3.connect(path/"world.sqlite3") as db:
                old.backup(db)
            with self.assertRaisesRegex(ValueError,"database anchor missing"):
                fence.require_startable(path,independent_release=True)

    def test_abort_release_requires_both_terminal_receipts(self):
        from services import shared_independent_release as release
        prepared=self.stage()
        out=apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
        with self.assertRaises(ValueError):
            release.release(self.source,self.id,self.ak,self.pins,prepared,confirm=self.confirm)
        inc=apply.abort(self.target,self.id,self.bk,self.pins,source_abort=out["receipt"],confirm=self.confirm)
        for path,key,proof,original in ((self.source,self.ak,inc["receipt"],self.snapshots[0]),(self.target,self.bk,out["receipt"],self.snapshots[1])):
            permit=release.release(path,self.id,key,self.pins,proof,confirm=self.confirm)
            self.assertEqual(self.read(path)["data"],original["data"])
            self.assertEqual(permit,fence.require_startable(path,independent_release=True))
            with self.assertRaises(ValueError): require_no_shared_reservation(path/"world.sqlite3")
            store=WorldStore(path)
            try:
                head=store.save(original["data"],expected_head=permit["head"])
                if path==self.source:
                    self.assertEqual(apply.abort(path,self.id,key,self.pins,confirm=self.confirm),out)
                else:
                    self.assertEqual(apply.abort(path,self.id,key,self.pins,confirm=self.confirm,source_abort=out["receipt"]),inc)
                self.assertEqual(store.load()["snapshotId"],head)
                self.assertFalse(self.inspect(path,key)["quarantined"])
            finally: store.close()
            # Corrupt the independent permit: no fallback to an old save.
            release.location(path).write_bytes(b'{}')
            with self.assertRaises(ValueError):
                fence.require_startable(path,independent_release=True)


    def test_released_latest_head_blocks_post_release_rollback_and_same_revision_edit(self):
        from services import shared_independent_release as release
        prepared=self.stage()
        out=self.run_apply(self.source,self.ak,prepared)
        inc=self.run_apply(self.target,self.bk,out["receipt"])
        permit=release.release(self.target,self.id,self.bk,self.pins,out["receipt"],confirm=self.confirm)
        store=WorldStore(self.target)
        try:
            old=self.root/"released-old.sqlite3"
            store.backup(old)
            head=store.save(store.load()["data"],expected_head=permit["head"])
            self.assertGreater(head,permit["head"])
            self.assertEqual(fence.require_startable(self.target,independent_release=True),permit)
            latest=self.root/"released-latest.sqlite3"
            store.backup(latest)
            # A valid, self-consistent same-revision edit is not the retained head.
            import hashlib,json
            from services.world_store import validate
            changed=store.load()["data"]
            changed["world"]["elapsed"]+=1
            raw=validate(changed)
            with store.db:
                store.db.execute("UPDATE snapshots SET payload=?,digest=? WHERE id=?",(raw,hashlib.sha256(raw).hexdigest(),head))
            with self.assertRaisesRegex(ValueError,"latest external head mismatch"):
                fence.require_startable(self.target,independent_release=True)
        finally: store.close()
        with sqlite3.connect(old) as previous,sqlite3.connect(self.target/"world.sqlite3") as db:
            previous.backup(db)
        with self.assertRaisesRegex(ValueError,"latest external head mismatch"):
            fence.require_startable(self.target,independent_release=True)
        with sqlite3.connect(latest) as current,sqlite3.connect(self.target/"world.sqlite3") as db:
            current.backup(db)
        self.assertEqual(fence.require_startable(self.target,independent_release=True),permit)

    def test_released_head_publication_failure_before_commit_fails_closed(self):
        from services import shared_independent_release as release
        from unittest.mock import patch
        prepared=self.stage()
        out=apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
        inc=apply.abort(self.target,self.id,self.bk,self.pins,source_abort=out["receipt"],confirm=self.confirm)
        permit=release.release(self.source,self.id,self.ak,self.pins,inc["receipt"],confirm=self.confirm)
        store=WorldStore(self.source)
        try:
            data=store.load()["data"]
            real=release.advance_checkpoint
            def interrupted(*args):
                real(*args)
                raise OSError("simulated failure after external publication")
            with patch.object(release,"advance_checkpoint",side_effect=interrupted):
                with self.assertRaises(OSError):
                    store.save(data,expected_head=permit["head"])
            self.assertEqual(store.load()["snapshotId"],permit["head"])
            with self.assertRaisesRegex(ValueError,"latest external head mismatch"):
                fence.require_startable(self.source,independent_release=True)
            with self.assertRaisesRegex(ValueError,"latest external head mismatch"):
                store.save(data,expected_head=permit["head"])
        finally: store.close()
        # Supervisor recovery owns engine.lock; the same recovery helper is
        # exercised here under the stopped-world lock.
        def resume(store,scope):
            return release.recover_pending(store.root)
        head=fence.with_stopped_active(self.source,resume)
        self.assertGreater(head,permit["head"])
        self.assertEqual(self.read(self.source)["snapshotId"],head)
        self.assertEqual(fence.require_startable(self.source,independent_release=True),permit)
        self.assertIsNone(fence.with_stopped_active(self.source,resume))



    def test_pending_replay_rejects_corrupt_candidate_and_unrelated_older_backup(self):
        from services import shared_independent_release as release
        from unittest.mock import patch
        prepared=self.stage()
        out=self.run_apply(self.source,self.ak,prepared)
        inc=self.run_apply(self.target,self.bk,out["receipt"])
        permit=release.release(self.target,self.id,self.bk,self.pins,out["receipt"],confirm=self.confirm)
        store=WorldStore(self.target)
        try:
            old=self.root/"old-after-release.sqlite3"
            store.backup(old)
            first=store.load()["data"]
            first["world"]["elapsed"]+=1
            head=store.save(first,expected_head=permit["head"])
            latest=self.root/"previous-head.sqlite3"
            store.backup(latest)
            candidate=store.load()["data"]
            candidate["world"]["elapsed"]+=2
            real=release.advance_checkpoint
            def interrupted(*args):
                real(*args)
                raise OSError("simulated crash after external publication")
            with patch.object(release,"advance_checkpoint",side_effect=interrupted):
                with self.assertRaises(OSError):
                    store.save(candidate,now=1234,expected_head=head)
            path=release.pending_path(self.target)
            exact=path.read_bytes()
            path.write_bytes(exact+b" ")
            with self.assertRaisesRegex(ValueError,"pending digest mismatch"):
                release.recover_pending(self.target)
            path.write_bytes(exact)
        finally: store.close()
        with sqlite3.connect(old) as db1,sqlite3.connect(self.target/"world.sqlite3") as db2:
            db1.backup(db2)
        with self.assertRaisesRegex(ValueError,"pending transition mismatch"):
            release.recover_pending(self.target)
        with sqlite3.connect(latest) as db1,sqlite3.connect(self.target/"world.sqlite3") as db2:
            db1.backup(db2)
        recovered=fence.with_stopped_active(self.target,lambda store,scope:release.recover_pending(store.root))
        final=self.read(self.target)
        self.assertEqual(final["snapshotId"],recovered)
        self.assertEqual(final["data"],candidate)
        self.assertEqual(final["savedAt"],1234)
        self.assertIsNone(fence.with_stopped_active(self.target,lambda store,scope:release.recover_pending(store.root)))


    def test_source_timeout_reconcile_never_guesses_target_outcome(self):
        from unittest.mock import patch
        from services import shared_migration_authority as authority
        from services import shared_independent_release as release
        prepared=self.stage()
        expires=authority.deadline(self.source,self.value,self.ak,self.prepare,self.pins)
        with patch.object(apply.time,"time",return_value=expires-1):
            self.assertEqual(apply.watch_source(self.source,self.id,self.ak,self.pins,confirm=self.confirm,max_wait=0)["phase"],"waiting")
            with self.assertRaisesRegex(ValueError,"watch source only"):
                apply.watch_source(self.target,self.id,self.bk,self.pins,confirm=self.confirm,max_wait=0)
        with patch.object(apply.time,"time",return_value=expires+1):
            self.assertEqual(apply.reconcile(self.target,self.id,self.bk,self.pins,confirm=self.confirm)["phase"],"waiting")
            with self.assertRaisesRegex(ValueError,"source timeout"):
                self.run_apply(self.source,self.ak,prepared)
            aborted=apply.watch_source(self.source,self.id,self.ak,self.pins,confirm=self.confirm,max_wait=0)
            self.assertEqual(aborted["phase"],"aborted")
            self.assertEqual(aborted,apply.reconcile(self.source,self.id,self.ak,self.pins,confirm=self.confirm))
            with self.assertRaises(ValueError):
                release.release(self.source,self.id,self.ak,self.pins,prepared,confirm=self.confirm)
            # The source can resume after its irreversible pre-debit abort
            # while the target is still unreachable and quarantined.
            resumed=apply.watch_source(self.source,self.id,self.ak,self.pins,confirm=self.confirm,max_wait=0,resume_on_abort=True)
            self.assertTrue(resumed["resumeAllowed"])
            self.assertFalse(resumed["quarantined"])
            permit=release.release(self.source,self.id,self.ak,self.pins,None,confirm=self.confirm)
            self.assertEqual(fence.require_startable(self.source,independent_release=True),permit)
            with self.assertRaises(ValueError): fence.require_startable(self.target,independent_release=True)
            store=WorldStore(self.source)
            try:
                head=store.save(store.load()["data"],expected_head=permit["head"])
                self.assertGreater(head,permit["head"])
            finally: store.close()
            with self.assertRaises(ValueError): self.run_apply(self.source,self.ak,prepared)
            # Simulate the restored link delivering the actual signed outcome.
            ack=apply.reconcile(self.target,self.id,self.bk,self.pins,confirm=self.confirm,peer_receipt=aborted["receipt"])
            self.assertEqual(ack["phase"],"abort_acknowledged")
            for path,key,proof,original in ((self.source,self.ak,ack["receipt"],self.snapshots[0]),(self.target,self.bk,aborted["receipt"],self.snapshots[1])):
                permit=release.release(path,self.id,key,self.pins,proof,confirm=self.confirm)
                self.assertEqual(self.read(path)["data"],original["data"])
                self.assertEqual(fence.require_startable(path,independent_release=True),permit)

    def test_timeout_replays_export_witness_instead_of_reversing_ownership(self):
        from unittest.mock import patch
        from services import shared_migration_authority as authority
        prepared=self.stage()
        expires=authority.deadline(self.source,self.value,self.ak,self.prepare,self.pins)
        with sqlite3.connect(self.source/"world.sqlite3") as db:
            db.execute("CREATE TRIGGER fail_timeout_export BEFORE UPDATE ON "+apply.TABLE+
                       " WHEN NEW.phase='exported' BEGIN SELECT RAISE(ABORT,'fault'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.run_apply(self.source,self.ak,prepared)
        with sqlite3.connect(self.source/"world.sqlite3") as db:
            db.execute("DROP TRIGGER fail_timeout_export")
        with patch.object(apply.time,"time",return_value=expires+1):
            exported=apply.reconcile(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
            self.assertEqual(exported["phase"],"exported")
            from services import shared_independent_release as release
            with self.assertRaises(ValueError): release.release(self.source,self.id,self.ak,self.pins,None,confirm=self.confirm)
            self.assertEqual(apply.reconcile(self.target,self.id,self.bk,self.pins,confirm=self.confirm)["phase"],"waiting")
            imported=apply.reconcile(self.target,self.id,self.bk,self.pins,confirm=self.confirm,peer_receipt=exported["receipt"])
            self.assertEqual(imported["phase"],"imported")
            self.assertEqual(self.read(self.source)["data"]["world"]["creatures"],[])
            self.assertEqual(self.read(self.target)["data"]["world"]["creatures"][0]["uuid"],UID)
            with self.assertRaises(ValueError): apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)

    def test_missing_deadline_rejects_fresh_export_without_resetting_timer(self):
        from services import shared_migration_authority as authority
        prepared=self.stage()
        path=authority.root_for(self.source,self.ak)/authority._name(self.value,"deadline")
        path.unlink()
        with self.assertRaisesRegex(ValueError,"deadline missing"):
            self.run_apply(self.source,self.ak,prepared)
        with self.assertRaisesRegex(ValueError,"deadline missing"):
            apply.stage(self.source,*self.snapshots,self.value,self.prepare,self.pins,self.ak,REPO,confirm=self.confirm,now=1001)
        self.assertFalse(path.exists())
        self.assertEqual(self.read(self.source),self.snapshots[0])
        self.assertEqual(apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)["phase"],"aborted")


    def terminal_endpoints(self):
        import ipaddress
        from services import shared_tls as tls, shared_terminal_link as link
        ac=tls.certificate(self.root/"identity-a")[3]
        bc=tls.certificate(self.root/"identity-b")[3]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        a=link.Endpoint(self.source,self.root/"identity-a",tls.Trust([bc.read_text()]),self.value,net,confirm=self.confirm)
        b=link.Endpoint(self.target,self.root/"identity-b",tls.Trust([ac.read_text()]),self.value,net,confirm=self.confirm)
        return a,b

    def terminal_listener(self,endpoint):
        import threading
        from services import shared_terminal_link as link
        server=link.Listener(endpoint,"127.0.0.1",0)
        thread=threading.Thread(target=server.serve,daemon=True)
        thread.start()
        def close():
            server.close();thread.join(7)
        self.addCleanup(close)
        return server,close

    def test_terminal_link_timeout_partition_source_resumes_before_target_reconnect(self):
        import fcntl
        from unittest.mock import patch
        from services import shared_migration_authority as authority
        from services import shared_terminal_link as link
        prepared=self.stage()
        a,b=self.terminal_endpoints()
        expires=authority.deadline(self.source,self.value,self.ak,self.prepare,self.pins)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener,close=self.terminal_listener(a)
            self.assertEqual(b.tick("127.0.0.1",listener.port)["phase"],"staged")
            close()
            with patch.object(apply.time,"time",return_value=expires+1):
                self.assertEqual(b.tick("127.0.0.1",listener.port)["phase"],"staged")
                result=a.tick("127.0.0.1",listener.port)
                self.assertEqual(result["phase"],"aborted")
                self.assertTrue(result["released"])
            # Source is now independently running (supervisor and engine
            # locks held), not available to the stopped-world inspector.
            with (self.source/"supervisor.lock").open("a") as supervisor,(self.source/"engine.lock").open("a") as engine:
                fcntl.flock(supervisor,fcntl.LOCK_EX|fcntl.LOCK_NB)
                fcntl.flock(engine,fcntl.LOCK_EX|fcntl.LOCK_NB)
                store=WorldStore(self.source)
                try:
                    original=store.load()
                    head=store.save(original["data"],expected_head=original["snapshotId"])
                    listener2,_=self.terminal_listener(a)
                    resumed=b.tick("127.0.0.1",listener2.port)
                    self.assertEqual(resumed["phase"],"abort_acknowledged")
                    self.assertTrue(resumed["released"])
                    self.assertEqual(b.tick("127.0.0.1",listener2.port),resumed)
                    self.assertEqual(store.load()["snapshotId"],head)
                    self.assertEqual(self.read(self.target)["data"],self.snapshots[1]["data"])
                    self.assertEqual(store.load()["data"],self.snapshots[0]["data"])
                finally: store.close()

    def test_terminal_link_export_reconnect_acks_once_and_rejects_wrong_protocol(self):
        import socket
        from unittest.mock import patch
        from services import shared_terminal_link as link, shared_tls as tls
        prepared=self.stage()
        a,b=self.terminal_endpoints()
        out=self.run_apply(self.source,self.ak,prepared)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            server,_=self.terminal_listener(a)
            # Same pinned peer certificate, wrong protocol or transaction
            # still cannot get a receipt, let alone execute a mutation.
            ctx,_=tls.context(self.root/"identity-b",b.trust,False)
            with socket.create_connection(("127.0.0.1",server.port),timeout=3) as raw:
                with ctx.wrap_socket(raw,server_hostname=None) as sock:
                    with self.assertRaises((OSError,EOFError)):
                        tls.send(sock,b.request(),link.LIMIT)
                        tls.receive(sock,link.LIMIT)
            with socket.create_connection(("127.0.0.1",server.port),timeout=3) as raw:
                with b.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                    tls.send(sock,{**b.request(),"id":"0"*64},link.LIMIT)
                    with self.assertRaises((OSError,EOFError)): tls.receive(sock,link.LIMIT)
            self.assertEqual(a.state()["phase"],"exported")
            self.assertFalse(a.state()["released"])
            self.assertEqual(b.state()["phase"],"staged")
            imported=b.tick("127.0.0.1",server.port)
            self.assertEqual(imported["phase"],"imported")
            self.assertTrue(imported["released"])
            target,_=self.terminal_listener(b)
            released=a.tick("127.0.0.1",target.port)
            self.assertTrue(released["released"])
            self.assertEqual(released["receipt"],out["receipt"])
            heads=[self.read(path)["snapshotId"] for path in (self.source,self.target)]
            for _ in range(2):
                self.assertEqual(a.tick("127.0.0.1",target.port),released)
                self.assertEqual(b.tick("127.0.0.1",server.port),imported)
            self.assertEqual([self.read(path)["snapshotId"] for path in (self.source,self.target)],heads)
            self.assertEqual(self.read(self.source)["data"]["world"]["creatures"],[])
            self.assertEqual(self.read(self.target)["data"]["world"]["creatures"][0]["uuid"],UID)


    def test_supervisor_failed_activation_preserves_staged_epoch(self):
        prepared=self.stage()
        for path,key in ((self.source,self.ak),(self.target,self.bk)):
            worlds=Worlds(path)
            old=worlds.context()
            for _ in range(2):
                with self.assertRaises(ValueError): worlds.renew_activation()
                self.assertEqual(Worlds(path).context(),old)
                self.assertEqual(self.inspect(path,key)["phase"],"staged")
                with worlds.locked():
                    with self.assertRaises(ValueError): worlds.commit(worlds.read())
                self.assertEqual(Worlds(path).context(),old)
        out=self.run_apply(self.source,self.ak,prepared)
        self.assertEqual(out["phase"],"exported")

    def test_supervisor_terminal_lifecycle_recovers_before_epoch_and_serves_after_launch(self):
        import os
        import socket
        import time
        import fcntl
        from unittest.mock import patch
        from deployment import supervisor
        from services import shared_migration_authority as authority
        from services import shared_terminal_link as link, shared_tls as tls
        self.stage()
        _,target=self.terminal_endpoints()
        expires=authority.deadline(self.source,self.value,self.ak,self.prepare,self.pins)
        old_scope=Worlds(self.source).context()
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener,_=self.terminal_listener(target)
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as temp:
                temp.bind(("127.0.0.1",0));port=temp.getsockname()[1]
            config={"version":1,"confirm":self.confirm,"worldId":"legacy",
                    "identityRoot":str(self.root/"identity-a"),"intent":self.value,
                    "peerCertificate":tls.certificate(self.root/"identity-b")[3].read_text(),
                    "network":"192.168.1.0/24","address":"192.168.1.2","port":port,
                    "peerAddress":"192.168.1.3","peerPort":listener.port}
            path=self.root/"terminal-config.json"
            path.write_bytes(tx.canonical(config));path.chmod(0o600)
            started=[]
            def engine_session(ble,headless,extra,env,worlds,active,migration_attempted):
                self.assertEqual(active,"legacy")
                self.assertGreater(worlds.context()["worldEpoch"],old_scope["worldEpoch"])
                self.assertEqual(fence.require_startable(self.source,independent_release=True)["phase"],"aborted")
                with (self.source/"engine.lock").open("a") as engine:
                    fcntl.flock(engine,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    store=WorldStore(self.source)
                    try:
                        before=store.load()
                        head=store.save(before["data"],expected_head=before["snapshotId"])
                        end=time.monotonic()+10
                        while True:
                            result=target.tick("127.0.0.1",port)
                            if result["released"]: break
                            if time.monotonic()>end: self.fail("target did not recover from running source")
                            time.sleep(.1)
                        self.assertEqual(result["phase"],"abort_acknowledged")
                        self.assertEqual(store.load()["snapshotId"],head)
                        self.assertEqual(store.load()["data"],self.snapshots[0]["data"])
                        self.assertEqual(self.read(self.target)["data"],self.snapshots[1]["data"])
                    finally: store.close()
                started.append(True)
                return 0
            env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"HOME":str(self.root),
                 "NEONOCEAN_WORLD_ROOT":str(self.source),"NEONOCEAN_SHARED_TERMINAL_CONFIG":str(path)}
            with patch.dict(os.environ,env,clear=True),patch.object(supervisor,"check_script",return_value=0),patch.object(supervisor,"_run_session",side_effect=engine_session),patch.object(apply.time,"time",return_value=expires+1):
                self.assertEqual(supervisor.run(headless=True),0)
            self.assertEqual(started,[True])
            # Listener is torn down with the owning supervisor.
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as probe:
                probe.settimeout(.5)
                self.assertNotEqual(probe.connect_ex(("127.0.0.1",port)),0)


    def test_terminal_auto_discovery_retries_moved_peer_and_local_timeout_without_dns(self):
        from unittest.mock import patch
        from deployment.shared_terminal_lifecycle import TerminalLifecycle
        from services import shared_terminal_link as link, shared_migration_authority as authority
        self.stage()
        a,b=self.terminal_endpoints()
        expires=authority.deadline(self.source,self.value,self.ak,self.prepare,self.pins)
        source=TerminalLifecycle({},Worlds(self.source))
        target=TerminalLifecycle({},Worlds(self.target))
        for lifecycle,endpoint,address in ((source,a,"192.168.1.2"),(target,b,"192.168.1.3")):
            lifecycle.endpoint=endpoint
            lifecycle.config={"peerAddress":"auto","peerPort":0,"address":address,"port":18544}
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener,close=self.terminal_listener(a)
            old_port=listener.port
            close()
            with patch("deployment.shared_terminal_lifecycle.dns.browse",return_value=[]),patch.object(apply.time,"time",return_value=expires+1):
                self.assertTrue(source.cycle()["released"])
                self.assertFalse(target.cycle()["released"])
            listener2,_=self.terminal_listener(a)
            with patch("deployment.shared_terminal_lifecycle.dns.browse",side_effect=[
                [{"address":"192.168.1.3","port":18544},{"address":"192.168.1.2","port":old_port}],
                [{"address":"192.168.1.9","port":listener2.port}]]):
                self.assertFalse(target.cycle()["released"])
                result=target.cycle()
                self.assertTrue(result["released"])
                self.assertEqual(result["phase"],"abort_acknowledged")
                self.assertEqual(target.cycle(),result)
            self.assertEqual(self.read(self.source)["data"],self.snapshots[0]["data"])
            self.assertEqual(self.read(self.target)["data"],self.snapshots[1]["data"])

    def test_supervisor_terminal_restart_replays_pending_save_before_endpoint_read(self):
        import socket
        from unittest.mock import patch
        from deployment.shared_terminal_lifecycle import TerminalLifecycle
        from services import shared_independent_release as release, shared_terminal_link as link, shared_tls as tls
        self.stage()
        out=apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
        permit=release.release(self.source,self.id,self.ak,self.pins,None,confirm=self.confirm)
        store=WorldStore(self.source)
        try:
            candidate=store.load()["data"]
            candidate["world"]["elapsed"]+=3
            real=release.advance_checkpoint
            def interrupted(*args):
                real(*args)
                raise OSError("after durable external publication")
            with patch.object(release,"advance_checkpoint",side_effect=interrupted):
                with self.assertRaises(OSError): store.save(candidate,now=1235,expected_head=permit["head"])
        finally: store.close()
        with self.assertRaises(ValueError): fence.require_startable(self.source,independent_release=True)
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as temp:
            temp.bind(("127.0.0.1",0));port=temp.getsockname()[1]
        cfg={"version":1,"confirm":self.confirm,"worldId":"legacy","identityRoot":str(self.root/"identity-a"),
             "intent":self.value,"peerCertificate":tls.certificate(self.root/"identity-b")[3].read_text(),
             "network":"192.168.1.0/24","address":"192.168.1.2","port":port,"peerAddress":"auto","peerPort":0}
        path=self.root/"terminal-restart.json"
        path.write_bytes(tx.canonical(cfg));path.chmod(0o600)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"),patch("deployment.shared_terminal_lifecycle.dns.publish",return_value=None):
            with TerminalLifecycle({"NEONOCEAN_SHARED_TERMINAL_CONFIG":str(path)},Worlds(self.source),startup_budget=2) as lifecycle:
                self.assertTrue(lifecycle.endpoint.state()["released"])
                actual=self.read(self.source)
                self.assertEqual(actual["data"],candidate)
                self.assertEqual(actual["savedAt"],1235)
                self.assertGreater(actual["snapshotId"],permit["head"])
                self.assertEqual(lifecycle.endpoint.state()["receipt"],out["receipt"])
                self.assertIsNone(release.recover_pending(self.source))


    def test_terminal_auto_export_requires_local_opt_in_and_valid_prepared_proof(self):
        from unittest.mock import patch
        from services import shared_terminal_link as link
        self.stage()
        a,b=self.terminal_endpoints()
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            server,_=self.terminal_listener(b)
            source,_=self.terminal_listener(a)
            self.assertEqual(a.tick("127.0.0.1",server.port)["phase"],"staged")
            self.assertEqual(a.pull_prepared("127.0.0.1",server.port),self.inspect(self.target,self.bk)["prepared"])
            with patch.object(b,"handle",side_effect=lambda sock: (
                b.authenticate(sock),link.tls.receive(sock,link.LIMIT),
                link.tls.send(sock,{**b.request(),"kind":"terminal_prepared_result_v1","receipt":"0"*128},link.LIMIT))):
                with self.assertRaises(ValueError):
                    a.tick("127.0.0.1",server.port,auto_export=True)
            self.assertEqual(a.state()["phase"],"staged")
            self.assertEqual(self.read(self.source),self.snapshots[0])
            self.assertEqual(a.tick("127.0.0.1",server.port,auto_export=True)["phase"],"exported")
            self.assertFalse(a.state()["released"])
            self.assertTrue(b.tick("127.0.0.1",source.port)["released"])
            self.assertTrue(a.tick("127.0.0.1",server.port,auto_export=True)["released"])
            heads=[self.read(path)["snapshotId"] for path in (self.source,self.target)]
            for _ in range(2):
                a.tick("127.0.0.1",server.port,auto_export=True)
                b.tick("127.0.0.1",source.port)
            self.assertEqual([self.read(path)["snapshotId"] for path in (self.source,self.target)],heads)
            self.assertEqual(self.read(self.source)["data"]["world"]["creatures"],[])
            self.assertEqual(self.read(self.target)["data"]["world"]["creatures"][0]["uuid"],UID)


    def test_exported_source_continues_without_import_ack_and_reconciles_while_running(self):
        import fcntl
        from unittest.mock import patch
        from services import shared_independent_release as release, shared_terminal_link as link
        self.stage()
        a,b=self.terminal_endpoints()
        with self.assertRaises(ValueError):
            release.release(self.source,self.id,self.ak,self.pins,None,confirm=self.confirm,in_transit=True)
        with self.assertRaises(ValueError):
            release.release(self.target,self.id,self.bk,self.pins,None,confirm=self.confirm,in_transit=True)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener,close=self.terminal_listener(b)
            self.assertEqual(a.tick("127.0.0.1",listener.port,auto_export=True)["phase"],"exported")
            close()
            # The source has irrevocably debited its resident but the target
            # has not imported. No receipt or timeout can bring it back.
            self.assertFalse(a.tick()["released"])
            waiting=a.tick(resume_in_transit=True)
            self.assertTrue(waiting["released"])
            self.assertTrue(waiting["deliveryPending"])
            self.assertEqual(b.state()["phase"],"staged")
            with self.assertRaises(ValueError): fence.require_startable(self.target,independent_release=True)
            permit=fence.require_startable(self.source,independent_release=True)
            self.assertEqual(permit["kind"],release.IN_TRANSIT)
            with self.assertRaises(ValueError): apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
            with self.assertRaises(ValueError): a.acknowledge_delivery("0"*128)
            self.assertIsNone(release.delivery_record(self.source,permit))
            with (self.source/"supervisor.lock").open("a") as supervisor,(self.source/"engine.lock").open("a") as engine:
                fcntl.flock(supervisor,fcntl.LOCK_EX|fcntl.LOCK_NB)
                fcntl.flock(engine,fcntl.LOCK_EX|fcntl.LOCK_NB)
                store=WorldStore(self.source)
                try:
                    old=store.load();data=old["data"]
                    data["world"]["elapsed"]+=1
                    head=store.save(data,expected_head=old["snapshotId"])
                    self.assertEqual(store.load()["data"]["world"]["creatures"],[])
                    with self.assertRaisesRegex(ValueError,"exported resident cannot return"):
                        store.save(self.snapshots[0]["data"],expected_head=head)
                    source,_=self.terminal_listener(a)
                    imported=b.tick("127.0.0.1",source.port)
                    self.assertTrue(imported["released"])
                    target,_=self.terminal_listener(b)
                    acknowledged=a.tick("127.0.0.1",target.port)
                    self.assertFalse(acknowledged["deliveryPending"])
                    self.assertEqual(a.tick("127.0.0.1",target.port),acknowledged)
                    self.assertEqual(release.delivery_record(self.source,permit)["receipt"],imported["receipt"])
                    self.assertEqual(store.load()["snapshotId"],head)
                    self.assertEqual(fence.require_startable(self.source,independent_release=True),permit)
                    self.assertEqual(self.read(self.target)["data"]["world"]["creatures"][0]["uuid"],UID)
                finally: store.close()
            # A new endpoint after supervisor restart reads the same immutable
            # delivery record; neither the release nor the head is replaced.
            restarted,_=self.terminal_endpoints()
            self.assertFalse(restarted.state()["deliveryPending"])
            self.assertEqual(restarted.state()["receipt"],waiting["receipt"])
            delivery=release.location(self.source).with_name("delivery.json")
            exact=delivery.read_bytes()
            delivery.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"delivery evidence shape"): restarted.state()
            # Delivery metadata is not a license to mutate ecology.
            self.assertEqual(fence.require_startable(self.source,independent_release=True),permit)
            delivery.write_bytes(exact)
            self.assertFalse(restarted.state()["deliveryPending"])


    def test_target_committed_import_resumes_without_source_reconnect(self):
        from unittest.mock import patch
        prepared=self.stage()
        a,b=self.terminal_endpoints()
        exported=self.run_apply(self.source,self.ak,prepared)
        imported=self.run_apply(self.target,self.bk,exported["receipt"])
        before=self.read(self.target)
        self.assertFalse(b.state()["released"])
        with patch.object(b,"pull",side_effect=AssertionError("network must not be needed")):
            state=b.tick()
            self.assertTrue(state["released"])
            self.assertEqual(state["receipt"],imported["receipt"])
            self.assertEqual(b.tick(),state)
        self.assertEqual(self.read(self.target),before)
        self.assertEqual(fence.require_startable(self.target,independent_release=True)["phase"],"imported")
        self.assertEqual(self.read(self.source)["data"]["world"]["creatures"],[])
        self.assertEqual(before["data"]["world"]["creatures"][0]["uuid"],UID)

    def test_target_abort_release_publication_recovers_exact_anchor_offline(self):
        from unittest.mock import patch
        from services import shared_independent_release as release
        self.stage()
        a,b=self.terminal_endpoints()
        out=apply.abort(self.source,self.id,self.ak,self.pins,confirm=self.confirm)
        ack=apply.abort(self.target,self.id,self.bk,self.pins,confirm=self.confirm,source_abort=out["receipt"])
        real=release.settlement.put_once
        def interrupted(root,name,value):
            if name=="release.json": raise OSError("power loss before permit publication")
            return real(root,name,value)
        with patch.object(release.settlement,"put_once",side_effect=interrupted):
            with self.assertRaises(OSError):
                b.tick()
        self.assertFalse(release.present(self.target))
        self.assertTrue(release.checkpoint_path(self.target).is_file())
        with self.assertRaises(ValueError): fence.require_startable(self.target,independent_release=True)
        with sqlite3.connect(self.target/"world.sqlite3") as db:
            anchor=db.execute("SELECT value FROM metadata WHERE key=?",(release.KEY,)).fetchone()
        restarted=self.terminal_endpoints()[1]
        with patch.object(restarted,"pull",side_effect=AssertionError("network must not be needed")):
            state=restarted.tick()
        self.assertTrue(state["released"])
        self.assertEqual(state["receipt"],ack["receipt"])
        self.assertEqual(release.location(self.target).read_text(),anchor[0])
        self.assertEqual(self.read(self.target),self.snapshots[1])

    def test_source_committed_bilateral_release_publication_recovers_without_peer(self):
        from unittest.mock import patch
        from services import shared_independent_release as release
        prepared=self.stage()
        out=self.run_apply(self.source,self.ak,prepared)
        inc=self.run_apply(self.target,self.bk,out["receipt"])
        real=release.settlement.put_once
        def interrupted(root,name,value):
            if name=="head.json": raise OSError("power loss before checkpoint")
            return real(root,name,value)
        with patch.object(release.settlement,"put_once",side_effect=interrupted):
            with self.assertRaises(OSError):
                release.release(self.source,self.id,self.ak,self.pins,inc["receipt"],confirm=self.confirm)
        self.assertFalse(release.present(self.source))
        self.assertFalse(release.checkpoint_path(self.source).exists())
        with sqlite3.connect(self.source/"world.sqlite3") as db:
            anchor=db.execute("SELECT value FROM metadata WHERE key=?",(release.KEY,)).fetchone()
        a,_=self.terminal_endpoints()
        with patch.object(a,"pull",side_effect=AssertionError("network must not be needed")):
            state=a.tick()
        self.assertTrue(state["released"])
        self.assertNotIn("deliveryPending",state)
        self.assertEqual(release.location(self.source).read_text(),anchor[0])
        self.assertEqual(fence.require_startable(self.source,independent_release=True)["peerReceipt"],inc["receipt"])
