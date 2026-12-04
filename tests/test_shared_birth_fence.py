import fcntl
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from services import shared_birth_fence as birth, shared_birth_reservation as detached
from services import shared_world_fence as fence, shared_offline_apply as offline, shared_identity as keys
from services.shared_eligibility import offspring_preview
from services.world_store import WorldStore
from services.worlds import Worlds
import test_shared_transfer_lab as lab


class SharedBirthFenceTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.mother, self.father = self.root/"mother", self.root/"father"
        self.mk,self.m,mp = keys.device(self.root/"m")
        self.fk,self.f,fp = keys.device(self.root/"f")
        self.pins = {self.m:mp,self.f:fp}
        # Reuse the already CI-verified breeding fixture.
        fixture = lab.SharedBreedingPreviewTests()
        fixture.setUp()
        self.snapshots = []
        for root,data in ((self.mother,fixture.dst),(self.father,fixture.src)):
            store = WorldStore(root)
            try:
                store.save(data,now=1000)
                self.snapshots.append(store.load())
            finally: store.close()
        self.args = dict(source_owner=self.m,target_owner=self.f,
                         source_epoch=fence.maintenance_epoch(Worlds(self.mother).context(),self.m),
                         target_epoch=fence.maintenance_epoch(Worlds(self.father).context(),self.f),
                         request_id="5"*64,now=1001)
        p = offspring_preview(*self.snapshots,fixture.OTHER,lab.UID,lab.REPO,**self.args)
        self.assertTrue(p["candidate"],p["reasons"])
        self.value = p["proposal"]

    def stage(self,root=None,key=None,confirm=offline.CONFIRM):
        return birth.stage(root or self.mother,*self.snapshots,self.value,key or self.mk,self.pins,
                           lab.REPO,confirm=confirm,now=1001)

    def test_real_head_sealed_and_replay(self):
        a = self.stage()
        b = self.stage(self.father,self.fk)
        birth.verify(self.value,self.m,a["proof"],self.pins)
        birth.verify(self.value,self.f,b["proof"],self.pins)
        self.assertEqual(a,self.stage())
        self.assertFalse(a["birthAllowed"])
        self.assertFalse(b["resumeAllowed"])
        for i,root in enumerate((self.mother,self.father)):
            with self.assertRaisesRegex(ValueError,"seal active"):
                fence.require_startable(root)
            store = WorldStore(root)
            try:
                self.assertEqual(store.load(),self.snapshots[i])
                with self.assertRaisesRegex(ValueError,"seal active"):
                    store.save(self.snapshots[i]["data"])
            finally: store.close()
        fake = keys.sign(self.mk,detached.transcript(self.value,self.m)).hex()
        with self.assertRaisesRegex(ValueError,"fenced proof"):
            birth.verify(self.value,self.m,fake,self.pins)

    def test_explicit_confirmation_and_running_engine_lock(self):
        with self.assertRaises(ValueError):
            self.stage(confirm="no")
        with (self.mother/"engine.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError): self.stage()
        self.assertFalse((self.mother/fence.SEAL).exists())

    def test_changed_head_rejected_before_seal(self):
        store = WorldStore(self.mother)
        try: store.save(self.snapshots[0]["data"],now=1001)
        finally: store.close()
        with self.assertRaisesRegex(ValueError,"fence head"): self.stage()
        self.assertFalse((self.mother/fence.SEAL).exists())

    def test_crash_after_seal_never_recreates_row(self):
        original = offline.seal_create
        def interrupt(root,marker):
            original(root,marker)
            raise RuntimeError("fault")
        with patch.object(offline,"seal_create",side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError,"fault"): self.stage()
        with self.assertRaisesRegex(ValueError,"fenced row missing"): self.stage()
        with self.assertRaisesRegex(ValueError,"seal active"): fence.require_startable(self.mother)

    def test_corrupt_proof_rejects_replay(self):
        self.stage()
        with sqlite3.connect(self.mother/"world.sqlite3") as db:
            db.execute("UPDATE "+birth.TABLE+" SET proof=?",("0"*128,))
        with self.assertRaisesRegex(ValueError,"fenced proof"): self.stage()
        with self.assertRaisesRegex(ValueError,"seal active"): fence.require_startable(self.mother)


    def test_dual_fenced_receipts_recover_without_fresh_snapshot(self):
        a = self.stage()
        b = self.stage(self.father,self.fk)
        rid = self.value["body"]["requestId"]
        def inspect(root,key):
            return birth.inspect(root,rid,key,self.pins,confirm=offline.CONFIRM)
        def ack(root,key,proof):
            return birth.acknowledge(root,rid,key,self.pins,proof,confirm=offline.CONFIRM)
        self.assertEqual(inspect(self.mother,self.mk)["state"],"local_fenced")
        with self.assertRaises(ValueError): ack(self.mother,self.mk,a["proof"])
        fake = keys.sign(self.fk,detached.transcript(self.value,self.f)).hex()
        with self.assertRaises(ValueError): ack(self.mother,self.mk,fake)
        x = ack(self.mother,self.mk,b["proof"])
        y = ack(self.father,self.fk,a["proof"])
        self.assertEqual(x["state"],"dual_fenced")
        self.assertEqual(x,inspect(self.mother,self.mk))
        self.assertEqual(y,inspect(self.father,self.fk))
        self.assertEqual(x,ack(self.mother,self.mk,b["proof"]))
        self.assertEqual(a,self.stage())
        self.assertFalse(x["birthAllowed"])
        self.assertFalse(x["resumeAllowed"])
        for i,root in enumerate((self.mother,self.father)):
            store = WorldStore(root)
            try: self.assertEqual(store.load(),self.snapshots[i])
            finally: store.close()

    def test_peer_proof_failure_rolls_back_and_corruption_blocks(self):
        self.stage()
        b = self.stage(self.father,self.fk)
        rid = self.value["body"]["requestId"]
        with patch.object(birth,"_status",side_effect=RuntimeError("fault")):
            with self.assertRaisesRegex(RuntimeError,"fault"):
                birth.acknowledge(self.mother,rid,self.mk,self.pins,b["proof"],confirm=offline.CONFIRM)
        self.assertEqual(birth.inspect(self.mother,rid,self.mk,self.pins,confirm=offline.CONFIRM)["state"],"local_fenced")
        birth.acknowledge(self.mother,rid,self.mk,self.pins,b["proof"],confirm=offline.CONFIRM)
        with sqlite3.connect(self.mother/"world.sqlite3") as db:
            db.execute("UPDATE "+fence.BIRTH_PEER_TABLE+" SET proof=?",("0"*128,))
        with self.assertRaisesRegex(ValueError,"fenced proof"):
            birth.inspect(self.mother,rid,self.mk,self.pins,confirm=offline.CONFIRM)
        with self.assertRaisesRegex(ValueError,"fenced proof"): self.stage()

    def archive_child(self,root):
        # Inject an already-pruned historical archive row, independent of the
        # current snapshot. A valid historical UUID must never be reallocated.
        import hashlib
        from services.world_store import canonical
        uid=self.value["body"]["childUUID"]
        payload=canonical({"uuid":uid,"parents":[],"children":[],"removed_at":1})
        with sqlite3.connect(root/"world.sqlite3") as db:
            db.execute("INSERT INTO lineage_archive VALUES(?,?,?,?,?)",
                       ("prior-epoch",uid,1,payload,hashlib.sha256(payload).hexdigest()))

    def test_archived_child_identity_rejected_on_both_owners_before_seal(self):
        for i,(root,key) in enumerate(((self.mother,self.mk),(self.father,self.fk))):
            self.archive_child(root)
            with self.assertRaisesRegex(ValueError,"archived offspring identity conflict"):
                self.stage(root,key)
            self.assertFalse((root/fence.SEAL).exists())
            store=WorldStore(root)
            try:
                self.assertEqual(store.load(),self.snapshots[i])
                self.assertIsNone(store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(birth.TABLE,)).fetchone())
            finally: store.close()

    def test_archived_child_blocks_existing_receipt_and_peer_acknowledgement(self):
        self.stage()
        peer=self.stage(self.father,self.fk)
        self.archive_child(self.mother)
        rid=self.value["body"]["requestId"]
        with self.assertRaisesRegex(ValueError,"archived offspring identity conflict"):
            birth.inspect(self.mother,rid,self.mk,self.pins,confirm=offline.CONFIRM)
        with self.assertRaisesRegex(ValueError,"archived offspring identity conflict"):
            birth.acknowledge(self.mother,rid,self.mk,self.pins,peer["proof"],confirm=offline.CONFIRM)
        with self.assertRaisesRegex(ValueError,"seal active"):
            fence.require_startable(self.mother)
        with sqlite3.connect(self.mother/"world.sqlite3") as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(fence.BIRTH_PEER_TABLE,)).fetchone())

    def test_lost_seal_blocks_start_save_reset_and_ota(self):
        from deployment.software_release import require_no_shared_reservation
        self.stage()
        (self.mother/fence.SEAL).unlink()
        with self.assertRaisesRegex(ValueError,"external quarantine"):
            fence.require_startable(self.mother)
        with self.assertRaisesRegex(ValueError,"external quarantine"):
            require_no_shared_reservation(self.mother/"world.sqlite3")
        store = WorldStore(self.mother)
        try:
            for action in (lambda:store.save(self.snapshots[0]["data"]),store.reset):
                with self.assertRaisesRegex(ValueError,"external quarantine"): action()
            self.assertEqual(store.load(),self.snapshots[0])
        finally: store.close()
        with self.assertRaisesRegex(ValueError,"row without seal"): self.stage()

    def test_orphan_peer_table_blocks_without_seal(self):
        from deployment.software_release import require_no_shared_reservation
        with sqlite3.connect(self.mother/"world.sqlite3") as db:
            db.execute("CREATE TABLE "+fence.BIRTH_PEER_TABLE+"(request TEXT,proof TEXT)")
        with self.assertRaisesRegex(ValueError,"birth reservation active"):
            fence.require_startable(self.mother)
        with self.assertRaisesRegex(ValueError,"birth reservation active"):
            require_no_shared_reservation(self.mother/"world.sqlite3")
        with self.assertRaisesRegex(ValueError,"row without seal"): self.stage()


    def test_world_only_rollback_keeps_external_birth_quarantine(self):
        import shutil
        from deployment.software_release import require_no_shared_reservation
        backup=self.root/"before-birth"
        shutil.copytree(self.mother,backup)
        self.stage()
        shutil.rmtree(self.mother)
        shutil.copytree(backup,self.mother)
        with self.assertRaisesRegex(ValueError,"external quarantine"):
            fence.require_startable(self.mother)
        with self.assertRaisesRegex(ValueError,"external quarantine"):
            require_no_shared_reservation(self.mother/"world.sqlite3")
        with self.assertRaisesRegex(ValueError,"external quarantine"):
            self.stage()

    def test_engine_readiness_requires_dual_receipts_and_binds_exact_head(self):
        import json
        import subprocess
        from services import shared_v2_capsule as cap
        self.stage();peer=self.stage(self.father,self.fk)
        rid=self.value["body"]["requestId"]
        def prepare():
            return birth.engine_prepare(self.mother,rid,self.mk,self.pins,lab.REPO,"godot",confirm=offline.CONFIRM)
        with patch.object(birth,"run_engine") as launch:
            with self.assertRaisesRegex(ValueError,"dual fenced"): prepare()
            launch.assert_not_called()
        birth.acknowledge(self.mother,rid,self.mk,self.pins,peer["proof"],confirm=offline.CONFIRM)
        check={"eligible":True,"reasons":[],"reserve":3,"tissue":2,"gestationSeconds":25000000}
        def engine(args,**kwargs):
            root=Path(kwargs["env"]["NEONOCEAN_SHARED_BIRTH_CHECK_DIR"])
            value=json.loads((root/"input.json").read_text())
            self.assertEqual(value["data"],self.snapshots[0]["data"])
            self.assertEqual(value["uuid"],self.value["body"]["mother"]["uuid"])
            (root/"result.json").write_text(json.dumps(check))
            return subprocess.CompletedProcess(args,0,"")
        with patch.object(birth,"run_engine",side_effect=engine):
            result=prepare()
            self.assertEqual(result,prepare())
            self.assertFalse(result["birthAllowed"])
            self.assertFalse(result["ecologyWrites"])
            self.assertEqual(cap.verify("birth-engine-ready-v1",result["proof"],self.m,self.pins),result["observation"])
            self.assertEqual(result["observation"]["headDigest"],self.value["body"]["mother"]["headDigest"])
        store=WorldStore(self.mother)
        try: self.assertEqual(store.load(),self.snapshots[0])
        finally: store.close()


    def test_engine_pair_canonical_persistent_and_rejects_wrong_role(self):
        import json
        import subprocess
        from services import shared_v2_capsule as cap
        a=self.stage();b=self.stage(self.father,self.fk)
        rid=self.value["body"]["requestId"]
        for root,key,proof in ((self.mother,self.mk,b["proof"]),(self.father,self.fk,a["proof"])):
            birth.acknowledge(root,rid,key,self.pins,proof,confirm=offline.CONFIRM)
        def engine(args,**kwargs):
            path=Path(kwargs["env"]["NEONOCEAN_SHARED_BIRTH_CHECK_DIR"])
            (path/"result.json").write_text(json.dumps({"eligible":True,"reasons":[],"reserve":3,
                "tissue":2,"gestationSeconds":25000000}))
            return subprocess.CompletedProcess(args,0,"")
        with patch.object(birth,"run_engine",side_effect=engine):
            proofs=[birth.engine_prepare(root,rid,key,self.pins,lab.REPO,"godot",confirm=offline.CONFIRM)["proof"]
                    for root,key in ((self.mother,self.mk),(self.father,self.fk))]
        def pair(root,key,peer=None):
            return birth.pair_engine_ready(root,rid,key,self.pins,peer,confirm=offline.CONFIRM)
        with self.assertRaises(ValueError): pair(self.mother,self.mk)
        with self.assertRaises(ValueError): pair(self.mother,self.mk,proofs[0])
        wrong=dict(proofs[1]["body"],head=999)
        with self.assertRaises(ValueError): pair(self.mother,self.mk,cap.signed("birth-engine-ready-v1",wrong,self.fk))
        wrong=dict(proofs[1]["body"],check={**proofs[1]["body"]["check"],"gestationSeconds":1})
        with self.assertRaisesRegex(ValueError,"gestation mismatch"):
            pair(self.mother,self.mk,cap.signed("birth-engine-ready-v1",wrong,self.fk))
        x=pair(self.mother,self.mk,proofs[1]);y=pair(self.father,self.fk,proofs[0])
        self.assertEqual(x,y)
        self.assertEqual(x,pair(self.mother,self.mk))
        self.assertEqual(x,pair(self.father,self.fk))
        self.assertFalse(x["birthAllowed"])
        self.assertFalse(x["ecologyWrites"])
        self.assertFalse(x["resumeAllowed"])
        for i,root in enumerate((self.mother,self.father)):
            store=WorldStore(root)
            try: self.assertEqual(store.load(),self.snapshots[i])
            finally: store.close()


    def test_gestation_commit_reserves_single_maternal_slot_and_keeps_heads(self):
        import json
        import subprocess
        from services import shared_gestation_commit as gestation
        from services import shared_v2_capsule as cap
        from deployment.software_release import shared_external_fence
        a=self.stage();b=self.stage(self.father,self.fk)
        rid=self.value["body"]["requestId"]
        for root,key,proof in ((self.mother,self.mk,b["proof"]),(self.father,self.fk,a["proof"])):
            birth.acknowledge(root,rid,key,self.pins,proof,confirm=offline.CONFIRM)
        def engine(args,**kwargs):
            path=Path(kwargs["env"]["NEONOCEAN_SHARED_BIRTH_CHECK_DIR"])
            (path/"result.json").write_text(json.dumps({"eligible":True,"reasons":[],"reserve":3,
                "tissue":2,"gestationSeconds":25000000}))
            return subprocess.CompletedProcess(args,0,"")
        with patch.object(birth,"run_engine",side_effect=engine):
            proofs=[birth.engine_prepare(root,rid,key,self.pins,lab.REPO,"godot",confirm=offline.CONFIRM)["proof"]
                    for root,key in ((self.mother,self.mk),(self.father,self.fk))]
        birth.pair_engine_ready(self.mother,rid,self.mk,self.pins,proofs[1],confirm=offline.CONFIRM)
        birth.pair_engine_ready(self.father,rid,self.fk,self.pins,proofs[0],confirm=offline.CONFIRM)
        def commit(root,key,peer=None):
            return gestation.commit(root,rid,key,self.pins,peer,confirm=offline.CONFIRM)
        def inspect(root,key):
            return gestation.inspect(root,rid,key,self.pins,confirm=offline.CONFIRM)
        self.assertEqual(inspect(self.mother,self.mk)["state"],"ready")
        with self.assertRaises(ValueError): commit(self.mother,self.mk)
        with patch.object(gestation,"status",side_effect=RuntimeError("interrupted commit")):
            with self.assertRaises(RuntimeError): commit(self.father,self.fk)
        with self.assertRaisesRegex(ValueError,"requires commit retry"): inspect(self.father,self.fk)
        father=commit(self.father,self.fk)
        self.assertEqual(father,commit(self.father,self.fk))
        self.assertEqual(father["reservedOffspring"],0)
        self.assertEqual(father["state"],"father_committed")
        wrong=cap.signed(gestation.DOMAIN,{**father["localProof"]["body"],"planDigest":"a"*64},self.fk)
        with self.assertRaises(ValueError): commit(self.mother,self.mk,wrong)
        mother=commit(self.mother,self.mk,father["localProof"])
        self.assertEqual(mother["reservedOffspring"],1)
        self.assertEqual(mother,commit(self.mother,self.mk,father["localProof"]))
        self.assertEqual(mother["plan"]["childUUID"],self.value["body"]["childUUID"])
        self.assertEqual(mother["plan"]["childOwner"],self.m)
        done=gestation.acknowledge(self.father,rid,self.fk,self.pins,mother["localProof"],confirm=offline.CONFIRM)
        self.assertEqual(done["state"],"dual_committed")
        self.assertEqual(done,inspect(self.father,self.fk))
        self.assertEqual(mother,inspect(self.mother,self.mk))
        for i,(root,state) in enumerate(((self.mother,mother),(self.father,done))):
            self.assertEqual(state["gestationElapsed"],0)
            self.assertFalse(state["birthAllowed"])
            self.assertFalse(state["resumeAllowed"])
            with self.assertRaises(ValueError): fence.require_startable(root)
            store=WorldStore(root)
            try: self.assertEqual(store.load(),self.snapshots[i])
            finally: store.close()
        (shared_external_fence(self.father).parent/"birth-gestation-ack.json").write_bytes(b"{}")
        with self.assertRaises(ValueError): inspect(self.father,self.fk)

    def test_orphan_gestation_table_blocks_start_and_ota(self):
        from deployment.software_release import require_no_shared_reservation
        with sqlite3.connect(self.mother/"world.sqlite3") as db:
            db.execute("CREATE TABLE "+fence.GESTATION_TABLE+"(request TEXT)")
        with self.assertRaisesRegex(ValueError,"birth reservation active"): fence.require_startable(self.mother)
        with self.assertRaisesRegex(ValueError,"birth reservation active"):
            require_no_shared_reservation(self.mother/"world.sqlite3")


    def test_exact_parent_references_and_maternal_brood_candidate(self):
        import json
        import subprocess
        from services import shared_gestation_commit as gestation, shared_parent_reference as reference
        from services import shared_v2_capsule as cap
        # Legacy diagnostic fixtures have only size; install complete immutable
        # game genomes in both resident and lineage before the exact-head seal.
        self.snapshots=[]
        for i,root in enumerate((self.mother,self.father)):
            store=WorldStore(root)
            try:
                data=store.load()["data"];c=data["world"]["creatures"][0]
                genome={"hue":0.0,"size":1.0+i*.1,"speed":1.0,"boldness":.4,"mutated":False}
                c.update(genome=genome,generation=0,pos={"$vec2":[600,250]})
                data["life"]["lineage"][c["uuid"]].update(genome=genome,generation=0)
                store.save(data,now=1000);self.snapshots.append(store.load())
            finally: store.close()
        self.value=offspring_preview(*self.snapshots,lab.SharedBreedingPreviewTests.OTHER,lab.UID,lab.REPO,**self.args)["proposal"]
        a=self.stage();b=self.stage(self.father,self.fk)
        rid=self.value["body"]["requestId"]
        def engine(args,**kwargs):
            path=Path(kwargs["env"]["NEONOCEAN_SHARED_BIRTH_CHECK_DIR"])
            (path/"result.json").write_text(json.dumps({"eligible":True,"reasons":[],"reserve":3,
                "tissue":2,"gestationSeconds":25000000}))
            return subprocess.CompletedProcess(args,0,"")
        import ipaddress
        import threading
        from services import shared_birth_bootstrap as bootstrap, shared_birth_terminal_link as link, shared_tls as tls
        certs=[tls.certificate(self.root/x)[3].read_text() for x in ("m","f")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        bm=bootstrap.BootstrapEndpoint(self.mother,self.root/"m",tls.Trust([certs[1]]),net,rid,confirm=offline.CONFIRM)
        bf=bootstrap.BootstrapEndpoint(self.father,self.root/"f",tls.Trust([certs[0]]),net,rid,confirm=offline.CONFIRM)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            lm=link.Listener(bm,"127.0.0.1",0);lf=link.Listener(bf,"127.0.0.1",0)
            workers=[threading.Thread(target=x.serve,daemon=True) for x in (lm,lf)]
            for worker in workers: worker.start()
            try:
                with patch.object(birth,"run_engine",side_effect=engine) as run:
                    bm.tick("127.0.0.1",lf.port,lab.REPO,"godot")
                    bf.tick("127.0.0.1",lm.port,lab.REPO,"godot")
                    bm.tick("127.0.0.1",lf.port,lab.REPO,"godot")
                    self.assertEqual(run.call_count,2)
                    self.assertIsNotNone(bm.terminal)
                    self.assertIsNotNone(bf.terminal)
                    self.assertEqual(bm.terminal.plan,bf.terminal.plan)
                with patch.object(birth,"run_engine",side_effect=AssertionError("duplicate preflight")):
                    birth.engine_prepare(self.mother,rid,self.mk,self.pins,lab.REPO,"godot",confirm=offline.CONFIRM)
                    resumed=bootstrap.BootstrapEndpoint(self.mother,self.root/"m",tls.Trust([certs[1]]),net,rid,confirm=offline.CONFIRM)
                    self.assertEqual(resumed.terminal.plan,bm.terminal.plan)
            finally:
                lm.close();lf.close()
                for worker in workers: worker.join(7)
        # Automatic commit from independently sealed, engine-ready worlds.
        # Actual TLS listeners serve only durable proofs; only local ticks
        # can reserve or acknowledge. Exercise disconnect and replay.
        import ipaddress
        import threading
        from services import shared_birth_terminal_link as link, shared_tls as tls
        certs=[tls.certificate(self.root/x)[3].read_text() for x in ("m","f")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        me=link.Endpoint(self.mother,self.root/"m",tls.Trust([certs[1]]),net,rid,confirm=offline.CONFIRM,auto_prepare=True,auto_commit=True)
        fe=link.Endpoint(self.father,self.root/"f",tls.Trust([certs[0]]),net,rid,confirm=offline.CONFIRM,auto_prepare=True,auto_commit=True)
        # Loopback substitutes for the private LAN only inside this fixture.
        # The listener validates its bind address before the first client pull.
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            ml=link.Listener(me,"127.0.0.1",0);fl=link.Listener(fe,"127.0.0.1",0)
        workers=[threading.Thread(target=x.serve,daemon=True) for x in (ml,fl)]
        for worker in workers: worker.start()
        def export(root,key):
            return reference.export_parent(root,rid,key,self.pins,confirm=offline.CONFIRM)
        try:
            with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
                self.assertEqual(me.commitment(),(None,None))
                self.assertFalse(me.commit_pair("127.0.0.1",fl.port))
                self.assertIsNone(me.pull_parent("127.0.0.1",fl.port))
                self.assertFalse(fe.commit_pair("127.0.0.1",ml.port))
                father=fe.commitment()[0]
                self.assertIsNotNone(father)
                with self.assertRaisesRegex(ValueError,"dual gestation"): export(self.father,self.fk)
                with patch.object(me,"pull_commitment",side_effect=OSError("partition")):
                    self.assertFalse(me.commit_pair("127.0.0.1",fl.port))
                    self.assertEqual(me.commitment(),(None,None))
                self.assertTrue(me.commit_pair("127.0.0.1",fl.port))
                self.assertTrue(fe.commit_pair("127.0.0.1",ml.port))
                self.assertEqual(me.commitment(),tuple(reversed(fe.commitment())))
                self.assertEqual(fe.commitment()[0],father)
                with patch.object(fe,"pull_commitment",side_effect=AssertionError("unnecessary peer request")):
                    self.assertTrue(fe.commit_pair("127.0.0.1",ml.port))
        finally:
            ml.close();fl.close()
            for worker in workers: worker.join(7)
        m=export(self.mother,self.mk);f=export(self.father,self.fk)
        self.assertEqual(f,export(self.father,self.fk))
        def candidate(peer=None):
            return reference.prepare_maternal(self.mother,rid,self.mk,self.pins,peer,confirm=offline.CONFIRM)
        with self.assertRaises(ValueError): candidate()
        with self.assertRaises(ValueError): candidate(m)
        wrong=cap.signed(reference.DOMAIN,{**f["body"],"planDigest":"a"*64},self.fk)
        with self.assertRaises(ValueError): candidate(wrong)
        # Actual pinned TLS exchanges the retained signed genetic reference.
        # Only the owner-local scheduler can prepare the candidate. Native
        # invocation is isolated here; actual native fixtures are separate.
        import ipaddress
        import threading
        from services import shared_birth_terminal_link as link, shared_tls as tls
        certs=[tls.certificate(self.root/x)[3].read_text() for x in ("m","f")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        me=link.Endpoint(self.mother,self.root/"m",tls.Trust([certs[1]]),net,rid,confirm=offline.CONFIRM,auto_prepare=True)
        fe=link.Endpoint(self.father,self.root/"f",tls.Trust([certs[0]]),net,rid,confirm=offline.CONFIRM,auto_prepare=True)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener=link.Listener(fe,"127.0.0.1",0)
            worker=threading.Thread(target=listener.serve,daemon=True);worker.start()
            try:
                self.assertEqual(me.pull_parent("127.0.0.1",listener.port),f)
                self.assertEqual(me.preparation(),(m,False,False))
                with patch.object(reference,"materialize_native") as materialize:
                    self.assertTrue(me.prepare_native("127.0.0.1",listener.port,lab.REPO,"godot"))
                    materialize.assert_called_once_with(self.mother,rid,self.mk,self.pins,lab.REPO,"godot",confirm=offline.CONFIRM)
                self.assertEqual(me.preparation(),(m,True,False))
            finally:
                listener.close();worker.join(7)
            # Retry from the durable maternal candidate without any peer.
            with patch.object(reference,"materialize_native") as materialize, patch.object(me,"pull_parent",side_effect=AssertionError("unnecessary peer pull")):
                self.assertTrue(me.prepare_native("127.0.0.1",listener.port,lab.REPO,"godot"))
                materialize.assert_called_once()
            me.policy_guard=lambda:False
            with self.assertRaisesRegex(ValueError,"policy"):
                me.prepare_native("127.0.0.1",listener.port,lab.REPO,"godot")
        # Reopen the actual bootstrap endpoint after both commitments and
        # the exact maternal candidate have been retained. It must not
        # require a fresh readiness packet merely to advance local ticks.
        resumed=bootstrap.BootstrapEndpoint(self.mother,self.root/"m",tls.Trust([certs[1]]),net,rid,confirm=offline.CONFIRM)
        self.assertTrue(resumed.terminal.can_continue_locally())
        state={"released":False,"outcome":None,"ack":None}
        with patch.object(resumed,"pull",side_effect=AssertionError("unnecessary readiness network request")), \
             patch.object(resumed.terminal,"tick",return_value=state) as advance:
            self.assertEqual(resumed.tick("127.0.0.1",1,lab.REPO,"godot"),state)
            advance.assert_called_once_with("127.0.0.1",1,lab.REPO,"godot",ticks=300,max_steps=1)
        resumed.policy_guard=lambda:False
        with self.assertRaisesRegex(ValueError,"policy"):
            resumed.tick("127.0.0.1",1,lab.REPO,"godot")
        result=candidate(f);body=result["body"];brood=body["broodCandidate"]
        self.assertEqual(result,candidate())
        self.assertEqual(result,candidate(f))
        self.assertEqual(brood["parents"],[self.value["body"]["mother"]["uuid"],self.value["body"]["father"]["uuid"]])
        self.assertEqual(brood["genome_a"],m["body"]["genome"])
        self.assertEqual(brood["genome_b"],f["body"]["genome"])
        self.assertEqual(brood["remaining_biological"],25000000)
        self.assertEqual(body["childUUID"],self.value["body"]["childUUID"])
        self.assertFalse(body["nativeApplyAllowed"])
        self.assertFalse(body["birthAllowed"])
        self.assertFalse(body["ecologyWrites"])
        # Simulate engine output using the existing canonical fixture. Native
        # execution itself is tested separately. Crash after receipt publish
        # but before SQLite commit; recovery must not execute Godot again.
        from copy import deepcopy
        after=deepcopy(self.snapshots[0]["data"])
        row=reference.native_brood(result)
        after["life"]["broods"].append(row)
        after["world"]["creatures"][0]["brooding"]=True
        real_run=subprocess.run
        def native(args,**kwargs):
            if "res://core/shared_gestation_materialize.gd" not in args:
                return real_run(args,**kwargs)
            path=Path(kwargs["env"]["NEONOCEAN_SHARED_GESTATION_DIR"])
            (path/"result.json").write_text(json.dumps(after))
            return subprocess.CompletedProcess(args,0,"")
        def materialize():
            return reference.materialize_native(self.mother,rid,self.mk,self.pins,lab.REPO,"godot",confirm=offline.CONFIRM)
        real=reference.persist_native_initial
        def interrupted(*args):
            real(*args)
            raise OSError("crash before sqlite commit")
        with patch.object(subprocess,"run",side_effect=native),patch.object(reference,"persist_native_initial",side_effect=interrupted):
            with self.assertRaisesRegex(OSError,"crash before sqlite commit"): materialize()
        def reject_native_rerun(args,**kwargs):
            if "res://core/shared_gestation_materialize.gd" in args:
                raise AssertionError("native engine rerun")
            return real_run(args,**kwargs)
        with patch.object(subprocess,"run",side_effect=reject_native_rerun):
            recovered=materialize()
            self.assertEqual(recovered,materialize())
        with sqlite3.connect(self.mother/"world.sqlite3") as db:
            rows=db.execute("SELECT payload,receipt FROM "+fence.NATIVE_GESTATION_TABLE).fetchall()
            self.assertEqual(len(rows),1)
            self.assertEqual(json.loads(rows[0][0]),after)
            self.assertEqual(json.loads(rows[0][1]),recovered)
        for i,root in enumerate((self.mother,self.father)):
            store=WorldStore(root)
            try: self.assertEqual(store.load(),self.snapshots[i])
            finally: store.close()


    def test_orphan_native_gestation_candidate_blocks_start_and_ota(self):
        from deployment.software_release import require_no_shared_reservation
        with sqlite3.connect(self.mother/"world.sqlite3") as db:
            db.execute("CREATE TABLE "+fence.NATIVE_GESTATION_TABLE+"(request TEXT)")
        with self.assertRaisesRegex(ValueError,"birth reservation active"):
            fence.require_startable(self.mother)
        with self.assertRaisesRegex(ValueError,"birth reservation active"):
            require_no_shared_reservation(self.mother/"world.sqlite3")


    def test_orphan_gestation_progress_blocks_start_and_ota(self):
        from deployment.software_release import require_no_shared_reservation
        with sqlite3.connect(self.mother/"world.sqlite3") as db:
            db.execute("CREATE TABLE "+fence.GESTATION_PROGRESS_TABLE+"(request TEXT)")
        with self.assertRaisesRegex(ValueError,"birth reservation active"): fence.require_startable(self.mother)
        with self.assertRaisesRegex(ValueError,"birth reservation active"):
            require_no_shared_reservation(self.mother/"world.sqlite3")
