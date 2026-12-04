import sqlite3
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from services import shared_v2_store as v2, shared_v2_capsule as cap, shared_identity as keys
from services import shared_world_fence as fence, shared_transfer_plan as plan
from services.world_store import WorldStore
from services.worlds import Worlds
from deployment.software_release import require_no_shared_reservation
from test_shared_transfer_lab import data, REPO, UID

class SharedV2StoreTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.src=self.root/"source";self.dst=self.root/"target"
        self.ak,self.a,ap=keys.device(self.root/"a");self.bk,self.b,bp=keys.device(self.root/"b")
        self.pins={self.a:ap,self.b:bp};self.confirm=v2.CONFIRM;self.id="9"*64
        for root,populated in ((self.src,True),(self.dst,False)):
            s=WorldStore(root)
            try: s.save(data(populated),now=1000)
            finally: s.close()
        self.before=[self.read(x) for x in (self.src,self.dst)]
        for root,key in ((self.src,self.ak),(self.dst,self.bk)): v2.enroll(root,key,confirmation=self.confirm)
    def read(self,root):
        s=WorldStore(root,readonly=True)
        try: return s.load()
        finally: s.close()
    def offer(self):
        return v2.offer(self.dst,self.bk,self.a,UID,self.id,REPO,confirmation=self.confirm,now=1001)
    def export(self,o):
        return v2.export(self.src,self.ak,self.pins,o,self.before[1],REPO,confirmation=self.confirm,now=1001)
    def arrival(self,c,now=1003):
        return v2.import_resident(self.dst,self.bk,self.pins,c,REPO,confirmation=self.confirm,now=now)
    def save(self,root,fn,now):
        s=WorldStore(root)
        try:
            old=s.load();fn(old["data"])
            return s.save(old["data"],now=now,expected_head=old["snapshotId"])
        finally: s.close()
    def test_target_advances_during_reservation_and_escrow_then_imports_latest(self):
        o=self.offer()
        self.save(self.dst,lambda d:d["world"].update(elapsed=150),1001)
        c=self.export(o)
        self.assertEqual(self.export(o),c)
        self.assertEqual(self.read(self.src)["data"]["world"]["creatures"],[])
        self.save(self.src,lambda d:d["world"].update(elapsed=160),1002)
        target_head=self.save(self.dst,lambda d:d["world"].update(elapsed=180),1002)
        before=self.read(self.dst)
        self.assertGreater(target_head,o["body"]["head"])
        receipt=self.arrival(c)
        arrived=self.read(self.dst)
        self.assertGreater(arrived["snapshotId"],target_head)
        self.assertEqual(arrived["data"]["world"]["elapsed"],180)
        self.assertEqual(plan.totals(arrived["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(arrived["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(self.arrival(c),receipt)
        self.assertEqual(self.read(self.dst),arrived)
        self.assertEqual(self.read(self.src)["data"]["world"]["elapsed"],160)
        for path in (self.src,self.dst):
            self.assertEqual(fence.require_startable(path,independent_release=True)["kind"],"resident_escrow_v2")
            with self.assertRaises(ValueError): require_no_shared_reservation(path/"world.sqlite3")
        s=WorldStore(self.src)
        try:
            with self.assertRaisesRegex(ValueError,"exported resident"):
                s.save(self.before[0]["data"],expected_head=s.load()["snapshotId"])
        finally: s.close()
    def test_migration_storage_rejects_balanced_unrelated_resource_and_counter_changes(self):
        from services.shared_ledger_gate import require_inventory
        offered=self.offer()
        reader=WorldStore(self.src,readonly=True)
        try: scope=v2.guard(self.src,reader.db)["scope"]
        finally: reader.close()
        candidate,capsule=cap.debit(self.before[0],self.before[1],offered,self.ak,self.pins,scope,REPO,1001)
        event={"id":self.id,"kind":"export","subject":UID,"capsule":capsule,"receipt":None}
        before=self.read(self.src)
        store=WorldStore(self.src)
        try:
            v2.validate_save(store.db,candidate,event)
            # Opposite external flux increments cancel and keep total mass
            # balanced, but do not belong to this signed migration.
            changed=deepcopy(candidate)
            m=changed["balance"]["materialLedger"]
            m["externalInput"]+=1;m["externalOutput"]+=1
            g=changed["balance"]["sixPoolGate"]
            g["input"]+=1;g["output"]+=1
            require_inventory(changed)
            with self.assertRaisesRegex(ValueError,"migration (ledger delta|unrelated ledger changed)"):
                store.save(changed,now=1001,expected_head=before["snapshotId"],_v2_event=event)
            self.assertEqual(store.load(),before)
            # Move mineral to stock with balanced local counters. Total
            # resident reserve mass and the five-pool total are unchanged.
            changed=deepcopy(candidate)
            bal=changed["balance"];eco=changed["ecology"]
            eco["nutrients"]-=.014;bal["stocks"]["krill"]+=1
            bal["materialLedger"]["mineralOut"]+=1
            bal["resourceLedger"]["stockAdded"]+=1
            require_inventory(changed)
            with self.assertRaisesRegex(ValueError,"unrelated resource changed"):
                store.save(changed,now=1001,expected_head=before["snapshotId"],_v2_event=event)
            self.assertEqual(store.load(),before)
            self.assertEqual(v2.events(store.db),[])
        finally: store.close()
        self.assertEqual(self.export(offered),capsule)

    def test_migration_isolation_rejects_unrelated_resident_change(self):
        current=deepcopy(self.before[0]["data"])
        after=deepcopy(current)
        after["world"]["creatures"][0]["health"]-=1
        event={"subject":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","kind":"import"}
        with self.assertRaisesRegex(ValueError,"unrelated resident changed"):
            v2.require_migration_isolation(current,after,event)

    def test_unsuitable_target_stays_in_transit_and_forgery_is_rejected(self):
        o=self.offer();c=self.export(o)
        self.save(self.dst,lambda d:d["ecology"].update(temperature=40),1002)
        before=self.read(self.dst)
        with self.assertRaisesRegex(ValueError,"water or policy"): self.arrival(c)
        self.assertEqual(self.read(self.dst),before)
        bad=deepcopy(c);bad["body"]["creature"]["health"]=100
        with self.assertRaises(ValueError): self.arrival(bad)
        self.assertEqual(self.read(self.dst),before)
        self.save(self.dst,lambda d:d["ecology"].update(temperature=10),1003)
        self.arrival(c,1004)
    def test_fault_before_sql_commit_recovers_same_capsule_and_rejects_rollback(self):
        o=self.offer()
        store=WorldStore(self.src)
        old=self.root/"old.sqlite3"
        try: store.backup(old)
        finally: store.close()
        real=v2.advance
        def interrupted(*args):
            real(*args);raise OSError("interrupted after external publication")
        with patch.object(v2,"advance",side_effect=interrupted):
            with self.assertRaises(OSError): self.export(o)
        self.assertEqual(self.read(self.src),self.before[0])
        with self.assertRaisesRegex(ValueError,"latest external head mismatch"):
            fence.require_startable(self.src,independent_release=True)
        recovered=fence.with_stopped_active(self.src,lambda store,scope:v2.recover_pending(store.root))
        self.assertGreater(recovered,self.before[0]["snapshotId"])
        self.assertIsNone(fence.with_stopped_active(self.src,lambda store,scope:v2.recover_pending(store.root)))
        c=self.export(o)
        self.arrival(c)
        latest=self.save(self.src,lambda d:d["world"].update(elapsed=161),1004)
        with sqlite3.connect(old) as a,sqlite3.connect(self.src/"world.sqlite3") as b:a.backup(b)
        with self.assertRaises(ValueError): fence.require_startable(self.src,independent_release=True)
        with self.assertRaises(ValueError): fence.with_stopped_active(self.src,lambda store,scope:v2.recover_pending(store.root))


    def test_v2_tls_delivery_during_source_engine_lock_and_target_busy_retry(self):
        import fcntl
        import ipaddress
        import threading
        from services import shared_v2_link as link, shared_tls as tls
        with (self.dst/"supervisor.lock").open("a") as supervisor,(self.dst/"engine.lock").open("a") as engine:
            fcntl.flock(supervisor,fcntl.LOCK_EX|fcntl.LOCK_NB)
            fcntl.flock(engine,fcntl.LOCK_EX|fcntl.LOCK_NB)
            o=self.offer()
        a=link.Endpoint(self.src,self.root/"a",tls.Trust([tls.certificate(self.root/"b")[3].read_text()]),o,ipaddress.IPv4Network("192.168.1.0/24"),REPO,confirmation=self.confirm)
        b=link.Endpoint(self.dst,self.root/"b",tls.Trust([tls.certificate(self.root/"a")[3].read_text()]),o,a.network,REPO,confirmation=self.confirm)
        self.assertEqual(a.state()["phase"],"waiting")
        capsule=self.export(o)
        listeners=[];threads=[]
        def serve(endpoint):
            listener=link.Listener(endpoint,"127.0.0.1",0)
            listeners.append(listener)
            thread=threading.Thread(target=listener.serve,daemon=True)
            threads.append(thread);thread.start()
            return listener
        try:
            with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
                source=serve(a)
                with (self.src/"supervisor.lock").open("a") as supervisor,(self.src/"engine.lock").open("a") as engine:
                    fcntl.flock(supervisor,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    fcntl.flock(engine,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    source_head=self.save(self.src,lambda d:d["world"].update(elapsed=161),1002)
                    with (self.dst/"engine.lock").open("a") as target_engine:
                        fcntl.flock(target_engine,fcntl.LOCK_EX|fcntl.LOCK_NB)
                        before=self.read(self.dst)
                        with self.assertRaises(OSError): b.tick("127.0.0.1",source.port,now=1003)
                        self.assertEqual(self.read(self.dst),before)
                    self.save(self.dst,lambda d:d["world"].update(elapsed=181),1002)
                    self.assertEqual(b.tick("127.0.0.1",source.port,now=1003)["phase"],"imported")
                    arrived=self.read(self.dst)
                    target=serve(b)
                    self.assertEqual(a.state()["phase"],"in_transit")
                    self.assertEqual(a.tick("127.0.0.1",target.port)["phase"],"delivered")
                    self.assertEqual(a.tick("127.0.0.1",target.port)["phase"],"delivered")
                    self.assertEqual(a.state()["capsule"],capsule)
                    self.assertEqual(self.read(self.src)["snapshotId"],source_head)
                    self.assertEqual(self.read(self.dst),arrived)
        finally:
            for listener in listeners: listener.close()
            for thread in threads: thread.join(7)

    def test_distinct_world_with_same_device_key_cannot_import_capsule(self):
        o=self.offer();capsule=self.export(o)
        other=self.root/"other-target"
        store=WorldStore(other)
        try: store.save(data(False),now=1000)
        finally: store.close()
        enrollment=v2.enroll(other,self.bk,confirmation=self.confirm)
        self.assertNotEqual(enrollment["scope"],o["body"]["targetScope"])
        before=self.read(other)
        with self.assertRaisesRegex(ValueError,"target scope"):
            v2.import_resident(other,self.bk,self.pins,capsule,REPO,confirmation=self.confirm,now=1001)
        self.assertEqual(self.read(other),before)
        self.arrival(capsule)

    def test_multiple_distinct_residents_use_same_enrolled_worlds(self):
        from test_shared_runtime import calibration_fixture
        src=self.root/"multi-source";dst=self.root/"multi-target"
        d=data(True)
        second="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        creature=deepcopy(d["world"]["creatures"][0]);creature.update(uuid=second,id=2)
        d["world"]["creatures"].append(creature);d["world"]["next_id"]=3
        row=deepcopy(d["life"]["lineage"][UID]);row["uuid"]=second;d["life"]["lineage"][second]=row
        d["balance"].update(calibration_fixture(body=25,digest=4,gut=6,mineral=d["ecology"]["nutrients"]/.014))
        d["balance"]["bodyShadowMasses"]={UID:12.5,second:12.5}
        for root,key,snapshot in ((src,self.ak,d),(dst,self.bk,data(False))):
            store=WorldStore(root)
            try: store.save(snapshot,now=1000)
            finally: store.close()
            v2.enroll(root,key,confirmation=self.confirm)
        for i,uid in enumerate((UID,second)):
            target=self.read(dst);now=1001+i
            o=v2.offer(dst,self.bk,self.a,uid,str(i+1)*64,REPO,confirmation=self.confirm,now=now)
            c=v2.export(src,self.ak,self.pins,o,target,REPO,confirmation=self.confirm,now=now)
            v2.import_resident(dst,self.bk,self.pins,c,REPO,confirmation=self.confirm,now=now)
        self.assertEqual(self.read(src)["data"]["world"]["creatures"],[])
        self.assertEqual({c["uuid"] for c in self.read(dst)["data"]["world"]["creatures"]},{UID,second})
        self.assertEqual(plan.totals(self.read(dst)["data"]),{"digest":4,"gut":6,"body":25})
        for root in (src,dst):
            store=WorldStore(root,readonly=True)
            try: self.assertEqual(len(v2.events(store.db)),2)
            finally: store.close()


    def test_offer_timeout_never_blocks_target_or_reverses_committed_escrow(self):
        offered=self.offer()
        before=self.read(self.src)
        with self.assertRaisesRegex(ValueError,"offer expired"):
            v2.export(self.src,self.ak,self.pins,offered,self.before[1],REPO,confirmation=self.confirm,now=offered["body"]["expiresAt"])
        self.assertEqual(self.read(self.src),before)
        forged=deepcopy(self.before[1]);forged["savedAt"]=1001
        with self.assertRaisesRegex(ValueError,"offered snapshot changed"):
            v2.export(self.src,self.ak,self.pins,offered,forged,REPO,confirmation=self.confirm,now=1001)
        c=self.export(offered)
        self.save(self.dst,lambda d:d["world"].update(elapsed=300),1200)
        self.assertEqual(v2.export(self.src,self.ak,self.pins,offered,self.before[1],REPO,confirmation=self.confirm,now=1201),c)
        self.arrival(c,1201)
        self.assertEqual(self.read(self.src)["data"]["world"]["creatures"],[])
        self.assertEqual(self.read(self.dst)["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(self.read(self.dst)["data"]["world"]["elapsed"],300)


    def test_frame_mailbox_exact_plan_commit_and_busy_slot(self):
        import os
        import time
        from services import shared_v2_frame as frame, shared_tls as tls, shared_transaction as tx
        from services.shared_independent_release import atomic_private
        stamp=time.time()
        self.save(self.src,lambda d:None,stamp)
        self.save(self.dst,lambda d:None,stamp)
        target=self.read(self.dst)
        offered=v2.offer(self.dst,self.bk,self.a,UID,self.id,REPO,confirmation=self.confirm,now=stamp+0.01,bind_activation=True)
        request={"kind":"export","offer":offered,"targetSnapshot":target}
        runtime=self.root/"frame-runtime";runtime.mkdir(mode=0o700)
        cfg=self.root/"frame-config.json"
        atomic_private(cfg,tx.canonical({"version":2,"confirmation":self.confirm,"identityRoot":str(self.root/"a"),
            "peerCertificate":tls.certificate(self.root/"b")[3].read_text(),"worldRoot":str(self.src)}))
        env={"NEONOCEAN_SHARED_V2_FRAME":"1","NEONOCEAN_RUNTIME_DIR":str(runtime),"NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(cfg)}
        with patch.dict(os.environ,env,clear=True):
            self.assertTrue(frame.enqueue(runtime,request))
            self.assertFalse(frame.enqueue(runtime,{"kind":"import","capsule":{}}))
            base=self.read(self.src)
            prepared=frame.plan(self.src,runtime,cfg,base["snapshotId"],REPO)
            self.assertEqual(self.read(self.src),base)
            # A certified expired plan has not attempted any authoritative
            # write. The source may continue local saves without quarantine.
            with patch.object(frame.time,"time",return_value=prepared["stamp"]+31):
                rejected=frame.commit(self.src,runtime,cfg,base["snapshotId"],REPO)
            self.assertEqual(rejected["error"],"precommit_expired")
            self.assertFalse(rejected["ok"])
            self.assertEqual(rejected["base"],base["snapshotId"])
            self.assertEqual(self.read(self.src),base)
            self.assertEqual(fence.require_startable(self.src,independent_release=True)["kind"],"resident_escrow_v2")
            # Closing sharing between plan and commit cannot debit a resident.
            from services import shared_control
            scope=Worlds(self.src).context()
            control_env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_WORLD_MASTER":str(self.src),
                         "NEONOCEAN_SHARED_POLICY":str(cfg)}
            def pause(value,revision):
                return shared_control.command(self.src,{"op":"shared_control_v1",**scope,
                    "paused":value,"revision":revision},scope,"owner",control_env)
            pause(True,0)
            blocked=frame.commit(self.src,runtime,cfg,base["snapshotId"],REPO)
            self.assertEqual(blocked["error"],"precommit_paused")
            self.assertEqual(self.read(self.src),base)
            with self.assertRaisesRegex(ValueError,"sharing paused"):
                frame.plan(self.src,runtime,cfg,base["snapshotId"],REPO)
            pause(False,1)
            self.assertEqual(frame.commit(self.src,runtime,cfg,base["snapshotId"],REPO)["error"],"precommit_paused")
            self.assertEqual(self.read(self.src),base)
            # An activation renewal invalidates even a freshly prepared plan.
            frame.plan(self.src,runtime,cfg,base["snapshotId"],REPO)
            Worlds(self.src).renew_activation()
            self.assertEqual(frame.commit(self.src,runtime,cfg,base["snapshotId"],REPO)["error"],"precommit_paused")
            self.assertEqual(self.read(self.src),base)

            # A managed runtime requires pinned policy and a fresh local
            # monotonic peer lease before preparing or committing a debit.
            release=self.root/"release";release.mkdir(mode=0o700)
            policy=self.root/"policy.json"
            atomic_private(policy,tx.canonical({"enabled":True,"address":"192.168.1.2","network":"192.168.1.0/24",
                "port":47832,"certificates":[tls.certificate(self.root/"b")[3].read_text()]}))
            managed={"NEONOCEAN_MANAGED_RELEASE":"1","NEONOCEAN_RELEASE_ROOT":str(release),
                     "NEONOCEAN_SHARED_STABLE_RUNTIME":"1","NEONOCEAN_SHARED_POLICY":str(policy)}
            with patch.dict(os.environ,managed):
                with self.assertRaisesRegex(ValueError,"fresh peer lease"):
                    frame.plan(self.src,runtime,cfg,base["snapshotId"],REPO)
                current_scope=Worlds(self.src).context()
                proof=cap.signed("admission",{"version":2,"id":self.id,"offerDigest":cap.hash_value(offered),"nonce":"1"*64,
                    "activation":offered["body"]["targetActivation"]},self.bk)
                frame.publish_export_lease(runtime,offered,current_scope,2,proof=proof,pins=self.pins)
                frame.plan(self.src,runtime,cfg,base["snapshotId"],REPO)
                with patch.object(frame.time,"monotonic",return_value=time.monotonic()+7):
                    self.assertEqual(frame.commit(self.src,runtime,cfg,base["snapshotId"],REPO)["error"],"precommit_paused")
                self.assertEqual(self.read(self.src),base)
                frame.publish_export_lease(runtime,offered,current_scope,2,proof=proof,pins=self.pins)
                frame.plan(self.src,runtime,cfg,base["snapshotId"],REPO)
                # A freshly valid lease is insufficient if the observation
                # topology generation changed after native candidate creation.
                # Exercise the real store plan/commit boundary and no-write result.
                with patch.object(frame,"dynamic_peer_admission",return_value=(True,"1"*64)):
                    fenced=frame.plan(self.src,runtime,cfg,base["snapshotId"],REPO)
                    self.assertEqual(fenced["topologyFence"],"1"*64)
                with patch.object(frame,"dynamic_peer_admission",return_value=(True,"2"*64)):
                    changed=frame.commit(self.src,runtime,cfg,base["snapshotId"],REPO)
                    self.assertEqual(changed["error"],"precommit_paused")
                    self.assertIn("topology generation changed",changed["detail"])
                    self.assertEqual(self.read(self.src),base)
                frame.publish_export_lease(runtime,offered,current_scope,2,proof=proof,pins=self.pins)
                frame.plan(self.src,runtime,cfg,base["snapshotId"],REPO)
                from services import shared_term_journal as journal
                with journal.admission(Path(self.ak).parent) as held:
                    self.assertTrue(held)
                    blocked=frame.commit(self.src,runtime,cfg,base["snapshotId"],REPO)
                    self.assertEqual(blocked["error"],"precommit_paused")
                    self.assertIn("term vote or commit busy",blocked["detail"])
                    self.assertEqual(self.read(self.src),base)
                import fcntl
                fd=os.open(policy.parent/".shared-trust-edit.lock",os.O_CREAT|os.O_RDWR,0o600)
                try:
                    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    self.assertEqual(frame.commit(self.src,runtime,cfg,base["snapshotId"],REPO)["error"],"precommit_paused")
                    self.assertEqual(self.read(self.src),base)
                finally: os.close(fd)
                atomic_private(policy,tx.canonical({"enabled":False,"address":"192.168.1.2",
                    "network":"192.168.1.0/24","port":47832,"certificates":[]}))
                self.assertEqual(frame.commit(self.src,runtime,cfg,base["snapshotId"],REPO)["error"],"precommit_paused")
                self.assertEqual(self.read(self.src),base)
                (release/"trial.json").write_text("{}")
                with self.assertRaisesRegex(ValueError,"runtime admission"):
                    frame.context(self.src,runtime,cfg)

            # An intervening fenced save invalidates the candidate.
            head=self.save(self.src,lambda d:d["world"].update(elapsed=200),time.time())
            with self.assertRaisesRegex(ValueError,"head changed"):
                frame.commit(self.src,runtime,cfg,base["snapshotId"],REPO)
            prepared=frame.plan(self.src,runtime,cfg,head,REPO)
            result=frame.commit(self.src,runtime,cfg,head,REPO)
            self.assertTrue(result["changed"])
            self.assertEqual(self.read(self.src)["data"]["world"]["elapsed"],200)
            self.assertEqual(self.read(self.src)["data"]["world"]["creatures"],[])
            # Exact replay returns existing receipt, never debits twice.
            frame.plan(self.src,runtime,cfg,result["snapshotId"],REPO)
            repeated=frame.commit(self.src,runtime,cfg,result["snapshotId"],REPO)
            self.assertFalse(repeated["changed"])
            self.assertEqual(repeated["snapshotId"],result["snapshotId"])
        self.arrival(prepared["event"]["capsule"],time.time())

    def test_delivery_epoch_rejects_old_endpoint_but_retains_committed_capsule(self):
        import ipaddress
        from services import shared_v2_link as link, shared_tls as tls
        offer=self.offer();capsule=self.export(offer)
        trust=tls.Trust([tls.certificate(self.root/"b")[3].read_text()])
        net=ipaddress.IPv4Network("192.168.1.0/24")
        def endpoint():
            return link.Endpoint(self.src,self.root/"a",trust,offer,net,REPO,confirmation=self.confirm)
        old=endpoint()
        self.assertEqual(old.state()["capsule"],capsule)
        before=self.read(self.src)
        Worlds(self.src).renew_activation()
        with self.assertRaisesRegex(ValueError,"activation changed"):
            old.state()
        self.assertEqual(endpoint().state()["capsule"],capsule)
        self.assertEqual(self.read(self.src),before)


    def test_frame_delivery_queues_without_acquiring_target_engine_lock(self):
        import fcntl
        import ipaddress
        import threading
        from services import shared_v2_link as link, shared_tls as tls, shared_v2_frame as frame
        o=self.offer();c=self.export(o)
        net=ipaddress.IPv4Network("192.168.1.0/24")
        a=link.Endpoint(self.src,self.root/"a",tls.Trust([tls.certificate(self.root/"b")[3].read_text()]),o,net,REPO,confirmation=self.confirm)
        b=link.Endpoint(self.dst,self.root/"b",tls.Trust([tls.certificate(self.root/"a")[3].read_text()]),o,net,REPO,confirmation=self.confirm)
        runtime=self.root/"target-runtime";runtime.mkdir(mode=0o700)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            server=link.Listener(a,"127.0.0.1",0);thread=threading.Thread(target=server.serve,daemon=True);thread.start()
            try:
                with (self.dst/"engine.lock").open("a") as lock:
                    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    before=self.read(self.dst)
                    b.policy_guard=lambda:False
                    self.assertEqual(b.tick("127.0.0.1",server.port,frame_runtime=runtime)["phase"],"waiting")
                    self.assertFalse((runtime/"v2-frame-request.json").exists())
                    b.policy_guard=lambda:True
                    self.assertEqual(b.tick("127.0.0.1",server.port,frame_runtime=runtime)["phase"],"waiting")
                    request=frame.read_private(runtime/"v2-frame-request.json",frame.REQUEST_LIMIT)
                    self.assertEqual(request,{"kind":"import","capsule":c})
                    self.assertEqual(b.tick("127.0.0.1",server.port,frame_runtime=runtime)["phase"],"waiting")
                    self.assertEqual(frame.read_private(runtime/"v2-frame-request.json",frame.REQUEST_LIMIT),request)
                    self.assertEqual(self.read(self.dst),before)
            finally: server.close();thread.join(7)

    def test_return_without_new_ownership_generation_cannot_recreate_original(self):
        offer=self.offer();capsule=self.export(offer);receipt=self.arrival(capsule)
        self.save(self.src,lambda d:d["world"].update(elapsed=200),1004)
        self.save(self.dst,lambda d:d["world"].update(elapsed=201),1004)
        before=[self.read(self.src),self.read(self.dst)]
        Worlds(self.src).renew_activation()
        Worlds(self.dst).renew_activation()
        # A return requires a new bilateral ownership generation, not a
        # local resurrection or reuse of the original import receipt.
        with self.assertRaisesRegex(ValueError,"subject already used"):
            v2.offer(self.src,self.ak,self.b,UID,"4"*64,REPO,confirmation=self.confirm,now=1005)
        self.assertEqual(self.arrival(capsule,1005),receipt)
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)
        self.assertNotIn(UID,{c["uuid"] for c in before[0]["data"]["world"]["creatures"]})
        self.assertIn(UID,{c["uuid"] for c in before[1]["data"]["world"]["creatures"]})

    def test_authorized_return_preserves_resident_and_journal_generation(self):
        first=self.offer();outbound=self.export(first);arrival=self.arrival(outbound)
        self.save(self.src,lambda d:d["world"].update(elapsed=200),1004)
        self.save(self.dst,lambda d:d["world"].update(elapsed=201),1004)
        source_open=self.read(self.src)
        return_id="4"*64
        offered=v2.return_offer(self.src,self.ak,self.b,UID,return_id,REPO,confirmation=self.confirm,now=1005)
        self.assertEqual(offered["body"]["returnOf"],{"id":self.id,"capsuleDigest":cap.hash_value(outbound)})
        bad=deepcopy(offered["body"]);bad["returnOf"]["capsuleDigest"]="0"*64
        with self.assertRaisesRegex(ValueError,"generation binding"):
            v2.export(self.dst,self.bk,self.pins,cap.signed("offer",bad,self.ak),source_open,REPO,confirmation=self.confirm,now=1005)
        returned=v2.export(self.dst,self.bk,self.pins,offered,source_open,REPO,confirmation=self.confirm,now=1005)
        self.assertEqual(v2.export(self.dst,self.bk,self.pins,offered,source_open,REPO,confirmation=self.confirm,now=1006),returned)
        # The original import remains an idempotent historical receipt.
        self.assertEqual(self.arrival(outbound,1006),arrival)
        self.assertFalse(self.read(self.src)["data"]["world"]["creatures"])
        self.assertFalse(self.read(self.dst)["data"]["world"]["creatures"])
        self.save(self.src,lambda d:d["world"].update(elapsed=300),1006)
        self.save(self.dst,lambda d:d["world"].update(elapsed=301),1006)
        receipt=v2.import_resident(self.src,self.ak,self.pins,returned,REPO,confirmation=self.confirm,now=1007)
        after=[self.read(self.src),self.read(self.dst)]
        self.assertEqual(v2.import_resident(self.src,self.ak,self.pins,returned,REPO,confirmation=self.confirm,now=1008),receipt)
        self.assertEqual([self.read(self.src),self.read(self.dst)],after)
        self.assertEqual(after[0]["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(after[0]["data"]["world"]["elapsed"],300)
        self.assertEqual(after[1]["data"]["world"]["elapsed"],301)
        self.assertEqual(plan.totals(after[0]["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(plan.totals(after[1]["data"]),{"digest":0,"gut":0,"body":0})
        for path in (self.src,self.dst):
            store=WorldStore(path,readonly=True)
            try:
                v2.guard(path,store.db)
                rows=v2.events(store.db)
                self.assertEqual(len(rows),2)
                self.assertEqual(sum(len(row)==5 for row in rows),1)
            finally: store.close()
            Worlds(path).renew_activation()
        # Reject copying the returned resident back into the departed world.
        store=WorldStore(self.dst)
        try:
            with self.assertRaisesRegex(ValueError,"exported resident"):
                store.save(after[0]["data"],expected_head=after[1]["snapshotId"])
        finally: store.close()
        # A second round trip uses a contiguous digest-bound generation chain.
        # The current owner can never accept an invitation referencing an
        # older historical generation, even when both signatures are valid.
        third=v2.return_offer(self.dst,self.bk,self.a,UID,"5"*64,REPO,confirmation=self.confirm,now=1009)
        self.assertEqual(third["body"]["returnOf"],{"id":return_id,"capsuleDigest":cap.hash_value(returned),"generation":2})
        forged=deepcopy(third["body"]);forged["returnOf"]=deepcopy(offered["body"]["returnOf"])
        with self.assertRaisesRegex(ValueError,"generation binding"):
            v2.export(self.src,self.ak,self.pins,cap.signed("offer",forged,self.bk),after[1],REPO,confirmation=self.confirm,now=1009)
        again=v2.export(self.src,self.ak,self.pins,third,after[1],REPO,confirmation=self.confirm,now=1009)
        self.arrival(again,1010)
        self.assertEqual(v2.import_resident(self.src,self.ak,self.pins,returned,REPO,confirmation=self.confirm,now=1010),receipt)
        self.assertFalse(self.read(self.src)["data"]["world"]["creatures"])
        fourth_target=self.read(self.src)
        fourth=v2.return_offer(self.src,self.ak,self.b,UID,"6"*64,REPO,confirmation=self.confirm,now=1011)
        self.assertEqual(fourth["body"]["returnOf"]["generation"],3)
        home=v2.export(self.dst,self.bk,self.pins,fourth,fourth_target,REPO,confirmation=self.confirm,now=1011)
        v2.import_resident(self.src,self.ak,self.pins,home,REPO,confirmation=self.confirm,now=1012)
        latest=[self.read(self.src),self.read(self.dst)]
        self.assertEqual(latest[0]["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertFalse(latest[1]["data"]["world"]["creatures"])
        self.assertEqual(plan.totals(latest[0]["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(plan.totals(latest[1]["data"]),{"digest":0,"gut":0,"body":0})
        for path in (self.src,self.dst):
            store=WorldStore(path,readonly=True)
            try:
                v2.guard(path,store.db)
                self.assertEqual(sorted(r[4] if len(r)==5 else 0 for r in v2.events(store.db)),[0,1,2,3])
            finally: store.close()
            Worlds(path).renew_activation()

    def test_provisioned_export_requires_fresh_peer_lease_and_exact_snapshot(self):
        import ipaddress
        import time
        from services import shared_v2_link as link, shared_tls as tls, shared_v2_frame as frame, shared_transaction as tx, shared_control
        from services.shared_independent_release import atomic_private
        from deployment.shared_v2_delivery import queue_provisioned_export
        stamp=time.time()
        self.save(self.src,lambda d:None,stamp)
        self.save(self.dst,lambda d:None,stamp)
        snapshot=self.read(self.dst)
        offer=v2.offer(self.dst,self.bk,self.a,UID,self.id,REPO,confirmation=self.confirm,now=stamp)
        endpoint=link.Endpoint(self.src,self.root/"a",tls.Trust([tls.certificate(self.root/"b")[3].read_text()]),offer,
            ipaddress.IPv4Network("192.168.1.0/24"),REPO,confirmation=self.confirm)
        runtime=self.root/"auto-runtime";runtime.mkdir(mode=0o700)
        path=self.root/"target-snapshot.json"
        atomic_private(path,tx.canonical(snapshot))
        config={"offer":offer,"targetSnapshotPath":str(path)}
        control=shared_control.read(self.src)
        self.assertFalse(queue_provisioned_export(endpoint,config,runtime,control))
        frame.publish_export_lease(runtime,offer,endpoint.scope,control["revision"])
        bad=deepcopy(snapshot);bad["data"]["world"]["elapsed"]+=1
        atomic_private(path,tx.canonical(bad))
        with self.assertRaisesRegex(ValueError,"snapshot mismatch"):
            queue_provisioned_export(endpoint,config,runtime,control)
        atomic_private(path,tx.canonical(snapshot))
        self.assertTrue(queue_provisioned_export(endpoint,config,runtime,control))
        self.assertFalse(queue_provisioned_export(endpoint,config,runtime,control))
        self.assertEqual(frame.read_private(runtime/"v2-frame-request.json",frame.REQUEST_LIMIT),
            {"kind":"export","offer":offer,"targetSnapshot":snapshot})
        self.assertEqual(self.read(self.src)["data"]["world"]["creatures"][0]["uuid"],UID)

    def test_ota_candidate_anchor_preserves_journal_and_detects_new_ownership(self):
        from contextlib import closing
        from deployment.software_release import file_digest
        before_offer=self.offer()
        backup=self.root/"ota-stage.sqlite3"
        record=v2.backup_ota_candidate(self.src,backup,confirmation=self.confirm)
        self.assertEqual(file_digest(backup),record["sha256"])
        self.assertEqual(backup.stat().st_mode&0o777,0o600)
        self.assertTrue(v2.verify_ota_reader(self.src,backup,record,REPO,confirmation=self.confirm))
        with self.assertRaisesRegex(ValueError,"lacks ownership reader"):
            v2.verify_ota_reader(self.src,backup,record,self.root,confirmation=self.confirm)
        with closing(sqlite3.connect(backup.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            self.assertEqual(v2.ota_anchor(self.src,db),record["anchor"])
        self.save(self.src,lambda d:d["world"].update(elapsed=201),1002)
        with self.assertRaisesRegex(ValueError,"frozen anchor changed"):
            v2.verify_ota_reader(self.src,backup,record,REPO,confirmation=self.confirm)
        with closing(sqlite3.connect((self.src/"world.sqlite3").resolve().as_uri()+"?mode=ro",uri=True)) as db:
            self.assertTrue(v2.require_ota_ownership_unchanged(record["anchor"],v2.ota_anchor(self.src,db)))
        v2.export(self.src,self.ak,self.pins,before_offer,self.before[1],REPO,confirmation=self.confirm,now=1003)
        with closing(sqlite3.connect((self.src/"world.sqlite3").resolve().as_uri()+"?mode=ro",uri=True)) as db:
            with self.assertRaisesRegex(ValueError,"ownership changed"):
                v2.require_ota_ownership_unchanged(record["anchor"],v2.ota_anchor(self.src,db))
        with closing(sqlite3.connect(backup.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            with self.assertRaisesRegex(ValueError,"external head mismatch"):
                v2.ota_anchor(self.src,db)
        self.assertFalse(self.read(self.src)["data"]["world"]["creatures"])
        # The new anchor is not a permission to restore older ownership.
        with self.assertRaises(ValueError):
            require_no_shared_reservation(self.src/"world.sqlite3")

    def test_target_activation_admission_rejects_old_offer_and_keeps_committed_delivery(self):
        import ipaddress
        import threading
        import time
        from services import shared_v2_link as link, shared_tls as tls, shared_v2_frame as frame
        from services import shared_control
        stamp=time.time()
        self.save(self.src,lambda d:None,stamp)
        self.save(self.dst,lambda d:None,stamp)
        offered=v2.offer(self.dst,self.bk,self.a,UID,self.id,REPO,
                         confirmation=self.confirm,now=stamp,bind_activation=True)
        target_snapshot=self.read(self.dst)
        net=ipaddress.IPv4Network("192.168.1.0/24")
        def endpoints(offer):
            return (link.Endpoint(self.src,self.root/"a",tls.Trust([tls.certificate(self.root/"b")[3].read_text()]),offer,net,REPO,confirmation=self.confirm),
                    link.Endpoint(self.dst,self.root/"b",tls.Trust([tls.certificate(self.root/"a")[3].read_text()]),offer,net,REPO,confirmation=self.confirm))
        runtime=self.root/"admission-runtime";runtime.mkdir(mode=0o700)
        listeners=[]
        def listen(endpoint):
            server=link.Listener(endpoint,"127.0.0.1",0)
            thread=threading.Thread(target=server.serve,daemon=True);thread.start()
            listeners.append((server,thread))
            return server.port
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            try:
                source,target=endpoints(offered)
                port=listen(target)
                proof=source.probe_admission("127.0.0.1",port)
                self.assertEqual(cap.verify_admission(proof,offered,self.pins)["activation"],offered["body"]["targetActivation"])
                with self.assertRaisesRegex(ValueError,"binding"):
                    cap.verify_admission(proof,offered,self.pins,"0"*64)
                with self.assertRaisesRegex(ValueError,"signed admission"):
                    frame.publish_export_lease(runtime,offered,source.scope,0)
                frame.publish_export_lease(runtime,offered,source.scope,0,proof=proof,pins=self.pins)
                self.assertTrue(frame.export_lease_valid(runtime,offered,source.scope,0,self.pins))
                before=self.read(self.src)
                Worlds(self.dst).renew_activation()
                source,new_target=endpoints(offered)
                port=listen(new_target)
                with self.assertRaises((OSError,EOFError,ValueError)):
                    source.probe_admission("127.0.0.1",port)
                with patch.object(frame.time,"monotonic",return_value=time.monotonic()+7):
                    self.assertFalse(frame.export_lease_valid(runtime,offered,source.scope,0,self.pins))
                self.assertEqual(self.read(self.src),before)
                new_offer=v2.offer(self.dst,self.bk,self.a,UID,"3"*64,REPO,
                    confirmation=self.confirm,now=time.time(),bind_activation=True)
                source,target=endpoints(new_offer)
                port=listen(target)
                fresh=source.probe_admission("127.0.0.1",port)
                with self.assertRaisesRegex(ValueError,"binding"):
                    cap.verify_admission(proof,new_offer,self.pins)
                self.assertNotEqual(fresh["body"]["activation"],proof["body"]["activation"])
                capsule=v2.export(self.src,self.ak,self.pins,new_offer,target_snapshot,REPO,
                                  confirmation=self.confirm,now=time.time())
                Worlds(self.dst).renew_activation()
                source,target=endpoints(new_offer)
                source_port=listen(source)
                self.assertEqual(target.tick("127.0.0.1",source_port)["phase"],"imported")
                self.assertEqual(self.read(self.dst)["data"]["world"]["creatures"][0]["uuid"],UID)
                self.assertFalse(self.read(self.src)["data"]["world"]["creatures"])
            finally:
                for server,thread in listeners: server.close();thread.join(7)

    def test_select_offer_automatically_chooses_eligible_founder_without_world_write(self):
        before=[self.read(self.src),self.read(self.dst)]
        selected=v2.select_offer(self.dst,self.bk,self.a,before[0],self.id,REPO,
                               confirmation=self.confirm,now=1001)
        self.assertEqual(selected["targetSnapshot"],before[1])
        self.assertEqual(selected["offer"]["body"]["subject"],UID)
        self.assertEqual(selected["offer"]["body"]["targetActivation"],v2.target_activation(self.dst))
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)
        protected=deepcopy(before[0])
        protected["data"]["world"]["creatures"][0]["protected"]=True
        self.assertIsNone(v2.select_offer(self.dst,self.bk,self.a,protected,self.id,REPO,
                                         confirmation=self.confirm,now=1001))
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)

    def test_automatic_selected_offer_discovery_snapshot_and_restart_cache(self):
        import ipaddress
        import threading
        import time
        from services import shared_v2_link as link, shared_tls as tls, shared_v2_frame as frame
        from services import shared_transaction as tx, shared_control
        from services.shared_independent_release import atomic_private
        from deployment.shared_v2_delivery import resolve_selected_bundle, resolve_offer, queue_provisioned_export
        stamp=time.time()
        self.save(self.src,lambda d:None,stamp)
        self.save(self.dst,lambda d:None,stamp)
        opening=[self.read(self.src),self.read(self.dst)]
        source_snapshot=self.root/"source-snapshot.json"
        atomic_private(source_snapshot,tx.canonical(opening[0]))
        selected_cfg={"selectSourceSnapshotPath":str(source_snapshot),
                      "selectedBundlePath":str(self.root/"selected-bundle.json")}
        bundle=resolve_selected_bundle(self.dst,selected_cfg,self.bk,self.pins,REPO,self.confirm,lambda:True)
        self.assertEqual(bundle["offer"]["body"]["subject"],UID)
        self.assertEqual(bundle,resolve_selected_bundle(self.dst,selected_cfg,self.bk,self.pins,REPO,self.confirm,lambda:True))
        certificates=[tls.certificate(self.root/x)[3].read_text() for x in ("a","b")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        target=link.Endpoint(self.dst,self.root/"b",tls.Trust([certificates[0]]),bundle["offer"],net,REPO,confirmation=self.confirm)
        runtime=self.root/"discovery-runtime";runtime.mkdir(mode=0o700)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener=link.Listener(target,"127.0.0.1",0)
            worker=threading.Thread(target=listener.serve,daemon=True);worker.start()
            try:
                fc={"identityRoot":str(self.root/"a"),"peerCertificate":certificates[1]}
                cfg={"discoverOfferPath":str(self.root/"discovered-offer.json"),"fetchTargetSnapshot":True,
                     "peerAddress":"127.0.0.1","peerPort":listener.port}
                with self.assertRaises((OSError,EOFError,ValueError)):
                    resolve_offer(cfg,net,fc,lambda:True)
                self.assertFalse(Path(cfg["discoverOfferPath"]).exists())
                target.bundle_provider=lambda:bundle
                offered=resolve_offer(cfg,net,fc,lambda:True)
                self.assertEqual(offered,bundle["offer"])
                source=link.Endpoint(self.src,self.root/"a",tls.Trust([certificates[1]]),offered,net,REPO,confirmation=self.confirm)
                proof=source.probe_admission("127.0.0.1",listener.port)
                control=shared_control.read(self.src)
                frame.publish_export_lease(runtime,offered,source.scope,control["revision"],proof=proof,pins=self.pins)
                cfg["offer"]=offered
                damaged=deepcopy(bundle);damaged["targetSnapshot"]["data"]["world"]["elapsed"]+=1
                target.bundle_provider=lambda:damaged
                with self.assertRaises((OSError,EOFError,ValueError)):
                    queue_provisioned_export(source,cfg,runtime,control)
                self.assertFalse((runtime/"v2-frame-request.json").exists())
                target.bundle_provider=lambda:bundle
                self.assertTrue(queue_provisioned_export(source,cfg,runtime,control))
                self.assertEqual(frame.read_private(runtime/"v2-frame-request.json",frame.REQUEST_LIMIT),
                    {"kind":"export","offer":offered,"targetSnapshot":opening[1]})
                self.assertFalse(queue_provisioned_export(source,cfg,runtime,control))
                self.assertEqual([self.read(self.src),self.read(self.dst)],opening)
                # Restart reuses exact durable offer, even if network is down.
                listener.close();worker.join(7)
                cfg.pop("offer")
                self.assertEqual(resolve_offer(cfg,net,fc,lambda:True),offered)
                with self.assertRaisesRegex(ValueError,"paused"):
                    resolve_offer(cfg,net,fc,lambda:False)
            finally:
                listener.close();worker.join(7)

    def test_cancel_uncommitted_offer_survives_activation_and_rejects_committed_reclaim(self):
        import ipaddress
        from contextlib import closing
        from services import shared_v2_link as link, shared_tls as tls
        offered=self.offer()
        before=self.read(self.src)
        proof=v2.cancel_uncommitted_offer(self.src,self.ak,self.pins,offered,confirmation=self.confirm)
        self.assertEqual(proof,v2.cancel_uncommitted_offer(self.src,self.ak,self.pins,offered,confirmation=self.confirm))
        Worlds(self.src).renew_activation()
        with self.assertRaisesRegex(ValueError,"cancelled before debit"):
            self.export(offered)
        self.assertEqual(self.read(self.src),before)
        endpoint=link.Endpoint(self.src,self.root/"a",tls.Trust([tls.certificate(self.root/"b")[3].read_text()]),offered,
                              ipaddress.IPv4Network("192.168.1.0/24"),REPO,confirmation=self.confirm)
        self.assertEqual(endpoint.state()["phase"],"cancelled")
        with closing(sqlite3.connect((self.src/"world.sqlite3").resolve().as_uri()+"?mode=ro",uri=True)) as db:
            self.assertEqual(v2.ota_anchor(self.src,db)["cancellations"],{self.id:cap.hash_value(proof)})
        replacement=v2.offer(self.dst,self.bk,self.a,UID,"2"*64,REPO,confirmation=self.confirm,now=1002)
        capsule=v2.export(self.src,self.ak,self.pins,replacement,self.before[1],REPO,confirmation=self.confirm,now=1002)
        with self.assertRaisesRegex(ValueError,"committed export"):
            v2.cancel_uncommitted_offer(self.src,self.ak,self.pins,replacement,confirmation=self.confirm)
        self.assertFalse(self.read(self.src)["data"]["world"]["creatures"])
        self.assertEqual(self.arrival(capsule)["body"]["id"],"2"*64)

    def test_completed_cycle_requires_source_durable_receipt_and_preserves_cache(self):
        import ipaddress
        import threading
        from services import shared_v2_link as link, shared_tls as tls, shared_transaction as tx
        from services.shared_independent_release import atomic_private
        from deployment.shared_v2_delivery import advance_completed_cycle
        offered=self.offer()
        capsule=self.export(offered)
        receipt=self.arrival(capsule)
        certs=[tls.certificate(self.root/x)[3].read_text() for x in ("a","b")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        source=link.Endpoint(self.src,self.root/"a",tls.Trust([certs[1]]),offered,net,REPO,confirmation=self.confirm)
        target=link.Endpoint(self.dst,self.root/"b",tls.Trust([certs[0]]),offered,net,REPO,confirmation=self.confirm)
        bundle={"offer":offered,"targetSnapshot":self.before[1]}
        path=self.root/"cycle-bundle.json";atomic_private(path,tx.canonical(bundle))
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener=link.Listener(source,"127.0.0.1",0)
            worker=threading.Thread(target=listener.serve,daemon=True);worker.start()
            cfg={"cycleOffers":True,"selectedBundlePath":str(path),"peerAddress":"127.0.0.1","peerPort":listener.port}
            try:
                with self.assertRaises((OSError,EOFError,ValueError)):
                    advance_completed_cycle(target,cfg,net,{},"imported")
                self.assertTrue(path.exists())
                source.state(ack=receipt)
                self.assertTrue(advance_completed_cycle(target,cfg,net,{},"imported"))
                self.assertFalse(path.exists())
                archive=path.parent/(path.name+".history")/(self.id+".json")
                from services import shared_v2_frame as frame
                record=frame.read_private(archive,link.OFFER_BUNDLE_LIMIT+cap.LIMIT+8192)
                self.assertEqual(record["cache"],bundle)
                self.assertEqual(cap.verify("delivered",record["proof"],self.a,self.pins)["receiptDigest"],cap.hash_value(receipt))
                self.assertEqual(self.arrival(capsule),receipt)
            finally: listener.close();worker.join(7)

    def test_code_only_ota_signed_activation_rollback_retains_latest_v2_head(self):
        self.run_code_only_ota_fixture(False)

    def test_code_only_ota_multiworld_rollback_retains_all_heads(self):
        self.run_code_only_ota_fixture(True)

    def test_code_only_ota_mixed_world_rollback_retains_both_heads(self):
        self.run_code_only_ota_fixture(True,mixed=True)

    def run_code_only_ota_fixture(self,multi,*,mixed=False):
        import hashlib
        import subprocess
        import zipfile
        from deployment import software_release as release
        from services.shared_tls import certificate
        release_root=self.root/"release";release_root.mkdir(mode=0o700)
        release.point(release_root/"current",REPO)
        # Carry a genuinely committed export into the update.
        offered=self.offer()
        capsule=self.export(offered)
        self.arrival(capsule)
        other=None
        if multi:
            uid="12345678-1234-4234-8234-123456789abc"
            worlds=Worlds(self.src)
            manifest=worlds.read()
            manifest["worlds"][uid]={"id":uid,"config":{"catalogVersion":1,"oceanId":"pacific","biomeId":"pacific_reef","mode":"pet","timeScale":30,"acceptProvisional":True}}
            manifest["active"]=uid
            other=worlds.world_root(uid)
            store=WorldStore(other)
            try: store.save(data(False),now=1000)
            finally: store.close()
            release.atomic(worlds.path,manifest)
            if not mixed: v2.enroll(self.src,self.ak,confirmation=self.confirm)
            manifest["active"]="legacy"
            release.atomic(worlds.path,manifest)
        # Sign a fixture bundle containing actual candidate Python readers and
        # ecological reference data. Renderer smoke is independently tested.
        files={}
        for folder in ("services","deployment","godot/data"):
            for path in (REPO/folder).rglob("*"):
                name=path.relative_to(REPO).as_posix()
                if path.is_file() and release.safe_name(name) and "__pycache__" not in name and path.suffix in (".py",".json",".csv",".txt",".gd",".tres"):
                    files[name]=path.read_bytes()
        files["godot/project.godot"]=(REPO/"godot/project.godot").read_bytes()
        signing=self.root/"release-key.pem";public=self.root/"release-public.pem"
        subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(signing)],check=True,capture_output=True)
        subprocess.run(["openssl","pkey","-in",str(signing),"-pubout","-out",str(public)],check=True,capture_output=True)
        manifest={"format":1,"build":1,"version":"1.0.0","architecture":"any","launcherAPI":1,"worldSchema":2,
                  "files":{k:hashlib.sha256(v).hexdigest() for k,v in files.items()}}
        msg=self.root/"manifest";sig=self.root/"signature";msg.write_bytes(release.canonical(manifest))
        subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(signing),"-rawin","-in",str(msg),"-out",str(sig)],check=True,capture_output=True)
        with zipfile.ZipFile(release_root/"candidate.zip","w",compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json",msg.read_bytes());z.writestr("signature.bin",sig.read_bytes())
            for name,raw in files.items(): z.writestr(name,raw)
        release.state(release_root,phase=release.QUEUED,candidate=1)
        env={"NEONOCEAN_SHARED_OTA_CODE_ONLY":"1","NEONOCEAN_LAUNCHER_SHARED_CODE_ONLY":"1",
             "XDG_DATA_HOME":str(self.root/"data"),"NEONOCEAN_SCENE_ROOT":str(self.root/"scenes"),
             "NEONOCEAN_ECOLOGY_ROOT":str(self.root/"ecology")}
        with patch.object(release,"smoke"),patch.object(release,"cognition_trial_preflight"):
            journal=release.activate(release_root,self.src,public,env)
        if multi:
            self.assertEqual(set(journal["sharedCodeOnlyAnchors"]),{"legacy",uid})
            self.assertEqual(bool(journal["sharedCodeOnlyAnchors"][uid].get("ordinary")),mixed)
            self.save(other,lambda d:d["world"].update(elapsed=245),1004)
            other_latest=self.read(other)
        else: self.assertIn("sharedCodeOnlyAnchor",journal)
        self.assertEqual((release_root/"current").resolve(),Path(journal["new"]))
        before=self.read(self.src)
        self.save(self.src,lambda d:d["world"].update(elapsed=250),1004)
        latest=self.read(self.src)
        self.assertGreater(latest["snapshotId"],before["snapshotId"])
        self.assertFalse(latest["data"]["world"]["creatures"])
        # Simulate power loss after the exact ordinary save was published to
        # the external checkpoint but before the SQLite transaction committed.
        real=v2.advance
        def interrupted(*args):
            real(*args);raise OSError("trial interrupted after external publication")
        with patch.object(v2,"advance",side_effect=interrupted):
            with self.assertRaises(OSError):
                self.save(self.src,lambda d:d["world"].update(elapsed=260),1005)
        self.assertEqual(self.read(self.src),latest)
        # Recovery must finish the exact pending save, then roll back only
        # the executable. It must never restore the pre-trial SQLite file.
        release.rollback(release_root,self.src)
        self.assertEqual((release_root/"current").resolve(),REPO.resolve())
        recovered=self.read(self.src)
        self.assertGreater(recovered["snapshotId"],latest["snapshotId"])
        self.assertEqual(recovered["data"]["world"]["elapsed"],260)
        self.assertFalse(recovered["data"]["world"]["creatures"])
        if multi: self.assertEqual(self.read(other),other_latest)
        self.assertFalse((release_root/"trial.json").exists())
        self.assertEqual(release.read(release_root/"software-state.json")["phase"],release.ROLLED_BACK)
        self.assertEqual(self.export(offered),capsule)

    def test_source_snapshot_bootstrap_selects_without_local_source_file(self):
        import ipaddress
        import threading
        import time
        from services import shared_v2_link as link, shared_tls as tls
        from deployment.shared_v2_delivery import resolve_selected_bundle
        stamp=time.time()
        self.save(self.src,lambda d:None,stamp)
        self.save(self.dst,lambda d:None,stamp)
        certs=[tls.certificate(self.root/x)[3].read_text() for x in ("a","b")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        source=link.SnapshotEndpoint(self.src,self.root/"a",tls.Trust([certs[1]]),net,lambda:True)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener=link.Listener(source,"127.0.0.1",0)
            worker=threading.Thread(target=listener.serve,daemon=True);worker.start()
            def fetch():
                return link.fetch_source_snapshot(self.root/"b",tls.Trust([certs[0]]),net,"127.0.0.1",listener.port)
            try:
                before=self.read(self.src)
                self.assertEqual(fetch(),before)
                cfg={"selectedBundlePath":str(self.root/"network-selected.json")}
                selected=resolve_selected_bundle(self.dst,cfg,self.bk,self.pins,REPO,self.confirm,lambda:True,source_fetch=fetch)
                self.assertEqual(selected["offer"]["body"]["subject"],UID)
                self.assertEqual(self.read(self.src),before)
                source.policy_guard=lambda:False
                with self.assertRaises((OSError,EOFError,ValueError)): fetch()
                # Persisted offers remain recoverable without refreshing snapshots.
                self.assertEqual(resolve_selected_bundle(self.dst,cfg,self.bk,self.pins,REPO,self.confirm,lambda:True,source_fetch=fetch),selected)
            finally: listener.close();worker.join(7)

    def test_expired_frame_cancellation_allows_proved_target_rotation_without_debit(self):
        import os
        import time
        import threading
        import ipaddress
        from services import shared_v2_frame as frame, shared_v2_link as link, shared_tls as tls, shared_transaction as tx
        from services.shared_independent_release import atomic_private
        from deployment.shared_v2_delivery import advance_completed_cycle
        offered=v2.offer(self.dst,self.bk,self.a,UID,self.id,REPO,confirmation=self.confirm,now=1001,bind_activation=True)
        before=[self.read(self.src),self.read(self.dst)]
        certs=[tls.certificate(self.root/x)[3].read_text() for x in ("a","b")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        source=link.Endpoint(self.src,self.root/"a",tls.Trust([certs[1]]),offered,net,REPO,confirmation=self.confirm)
        target=link.Endpoint(self.dst,self.root/"b",tls.Trust([certs[0]]),offered,net,REPO,confirmation=self.confirm)
        path=self.root/"expired-bundle.json"
        bundle={"offer":offered,"targetSnapshot":before[1]}
        atomic_private(path,tx.canonical(bundle))
        target.bundle_provider=lambda:bundle
        runtime=self.root/"cancel-runtime";runtime.mkdir(mode=0o700)
        cfg=self.root/"cancel-frame.json"
        atomic_private(cfg,tx.canonical({"version":2,"confirmation":self.confirm,"identityRoot":str(self.root/"a"),
            "peerCertificate":certs[1],"worldRoot":str(self.src)}))
        env={"NEONOCEAN_SHARED_V2_FRAME":"1","NEONOCEAN_RUNTIME_DIR":str(runtime),"NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(cfg)}
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener=link.Listener(source,"127.0.0.1",0)
            thread=threading.Thread(target=listener.serve,daemon=True);thread.start()
            target_listener=link.Listener(target,"127.0.0.1",0)
            target_thread=threading.Thread(target=target_listener.serve,daemon=True);target_thread.start()
            cycle={"cycleOffers":True,"selectedBundlePath":str(path),"peerAddress":"127.0.0.1","peerPort":listener.port}
            try:
                with self.assertRaises((OSError,EOFError,ValueError)):
                    link.discover_offer(self.root/"a",tls.Trust([certs[1]]),net,"127.0.0.1",target_listener.port)
                self.assertEqual(link.discover_offer(self.root/"a",tls.Trust([certs[1]]),net,"127.0.0.1",target_listener.port,accept_expired=True),offered)
                with self.assertRaises((OSError,EOFError,ValueError)):
                    source.fetch_bundle("127.0.0.1",target_listener.port)
                with self.assertRaises((OSError,EOFError,ValueError)):
                    advance_completed_cycle(target,cycle,net,{},"waiting")
                self.assertTrue(path.exists())
                with patch.dict(os.environ,env,clear=True):
                    self.assertTrue(frame.enqueue(runtime,{"kind":"cancel_expired","offer":offered}))
                    with self.assertRaisesRegex(ValueError,"not expired"):
                        frame.plan(self.src,runtime,cfg,before[0]["snapshotId"],REPO,now=1002)
                    plan_result=frame.plan(self.src,runtime,cfg,before[0]["snapshotId"],REPO)
                    self.assertIsNone(plan_result["data"])
                    self.assertEqual(source.state()["phase"],"waiting")
                    result=frame.commit(self.src,runtime,cfg,before[0]["snapshotId"],REPO)
                    self.assertTrue(result["ok"]);self.assertFalse(result["changed"])
                    self.assertEqual(result["snapshotId"],before[0]["snapshotId"])
                    self.assertEqual(frame.commit(self.src,runtime,cfg,before[0]["snapshotId"],REPO),result)
                self.assertEqual(source.state()["phase"],"cancelled")
                self.assertTrue(advance_completed_cycle(target,cycle,net,{},"waiting"))
                self.assertFalse(path.exists())
                archive=path.parent/(path.name+".history")/(self.id+".json")
                self.assertEqual(frame.read_private(archive,link.OFFER_BUNDLE_LIMIT+cap.LIMIT+8192)["cache"],bundle)
                self.assertEqual([self.read(self.src),self.read(self.dst)],before)
                with self.assertRaisesRegex(ValueError,"cancelled before debit"):
                    self.export(offered)
            finally:
                listener.close();thread.join(7)
                target_listener.close();target_thread.join(7)

    def test_signed_bilateral_refusal_refund_preserves_original_resident(self):
        import ipaddress
        import threading
        from services import shared_v2_link as link, shared_tls as tls
        offered=self.offer();capsule=self.export(offered)
        self.save(self.src,lambda d:d["world"].update(elapsed=200),1002)
        self.save(self.dst,lambda d:d["world"].update(elapsed=201),1002)
        before=[self.read(self.src),self.read(self.dst)]
        bad=cap.signed("refused",cap.refusal_body(capsule),self.ak)
        with self.assertRaises(ValueError):
            v2.refund_resident(self.src,self.ak,self.pins,capsule,bad,REPO,confirmation=self.confirm,now=1003)
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)
        proof=v2.refuse_resident(self.dst,self.bk,self.pins,capsule,confirmation=self.confirm,now=1003)
        target=self.read(self.dst)
        self.assertEqual(target["data"],before[1]["data"])
        self.assertEqual(v2.refuse_resident(self.dst,self.bk,self.pins,capsule,confirmation=self.confirm,now=1004),proof)
        with self.assertRaisesRegex(ValueError,"role conflict"):
            self.arrival(capsule,1004)
        self.assertEqual(self.read(self.dst),target)
        certs=[tls.certificate(self.root/x)[3].read_text() for x in ("a","b")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        source=link.Endpoint(self.src,self.root/"a",tls.Trust([certs[1]]),offered,net,REPO,confirmation=self.confirm)
        target_endpoint=link.Endpoint(self.dst,self.root/"b",tls.Trust([certs[0]]),offered,net,REPO,confirmation=self.confirm)
        self.assertEqual(target_endpoint.state()["phase"],"refused")
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener=link.Listener(target_endpoint,"127.0.0.1",0)
            thread=threading.Thread(target=listener.serve,daemon=True);thread.start()
            try:
                self.assertIsNone(source.pull("127.0.0.1",listener.port))
                proof=source.fetch_refusal("127.0.0.1",listener.port)
            finally: listener.close();thread.join(7)
        self.assertEqual(v2.refund_resident(self.src,self.ak,self.pins,capsule,proof,REPO,confirmation=self.confirm,now=1004),proof)
        self.assertEqual(source.state()["phase"],"refunded")
        self.assertIsNone(source.state()["capsule"])
        home=self.read(self.src)
        self.assertEqual(home["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(home["data"]["world"]["elapsed"],200)
        self.assertEqual(plan.totals(home["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(plan.totals(target["data"]),{"digest":0,"gut":0,"body":0})
        self.assertEqual(v2.refund_resident(self.src,self.ak,self.pins,capsule,proof,REPO,confirmation=self.confirm,now=1005),proof)
        self.assertEqual(self.read(self.src),home)
        for path in (self.src,self.dst):
            Worlds(path).renew_activation()
            store=WorldStore(path,readonly=True)
            try: v2.guard(path,store.db)
            finally: store.close()
        with self.assertRaisesRegex(ValueError,"terminal refund"):
            v2.return_offer(self.src,self.ak,self.b,UID,"4"*64,REPO,confirmation=self.confirm,now=1005)
        with self.assertRaisesRegex(ValueError,"role conflict"):
            self.arrival(capsule,1005)

    def prune_refund_departure(self,root,now):
        self.save(root,lambda d:d.update(archiveCandidates=[UID]),now)
        def prune(d):
            d["archiveCandidates"]=[]
            del d["life"]["lineage"][UID]
        self.save(root,prune,now+1)
        self.assertNotIn(UID,self.read(root)["data"]["life"]["lineage"])

    def test_signed_refund_after_departure_archived_preserves_mass_and_replay(self):
        capsule=self.export(self.offer())
        self.prune_refund_departure(self.src,1002)
        proof=v2.refuse_resident(self.dst,self.bk,self.pins,capsule,confirmation=self.confirm,now=1004)
        self.assertEqual(v2.refund_resident(self.src,self.ak,self.pins,capsule,proof,REPO,confirmation=self.confirm,now=1005),proof)
        home=self.read(self.src);target=self.read(self.dst)
        self.assertEqual(home["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(plan.totals(home["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertFalse(target["data"]["world"]["creatures"])
        self.assertEqual(v2.refund_resident(self.src,self.ak,self.pins,capsule,proof,REPO,confirmation=self.confirm,now=1006),proof)
        self.assertEqual([self.read(self.src),self.read(self.dst)],[home,target])

    def test_refund_rejects_corrupt_archived_departure_without_writes(self):
        capsule=self.export(self.offer())
        self.prune_refund_departure(self.src,1002)
        proof=v2.refuse_resident(self.dst,self.bk,self.pins,capsule,confirmation=self.confirm,now=1004)
        with sqlite3.connect(self.src/"world.sqlite3") as db:
            db.execute("UPDATE lineage_archive SET digest=? WHERE uuid=?",("0"*64,UID))
        before=[self.read(self.src),self.read(self.dst)]
        with self.assertRaisesRegex(ValueError,"archived departure unavailable"):
            v2.refund_resident(self.src,self.ak,self.pins,capsule,proof,REPO,confirmation=self.confirm,now=1005)
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)

    def test_return_after_departure_archive_pruned_via_stopped_and_frame_paths(self):
        import os
        import time
        from services import shared_v2_frame as frame, shared_tls as tls, shared_transaction as tx
        from services.shared_independent_release import atomic_private
        original=self.export(self.offer());self.arrival(original)
        self.prune_refund_departure(self.src,1004)
        before=[self.read(self.src),self.read(self.dst)]
        explicit=v2.return_offer(self.src,self.ak,self.b,UID,"5"*64,REPO,confirmation=self.confirm,now=1006,bind_activation=True)
        selected=v2.select_offer(self.src,self.ak,self.b,before[1],"5"*64,REPO,confirmation=self.confirm,now=1006,allow_returns=True)
        self.assertEqual(selected["offer"],explicit)
        self.assertEqual(selected["targetSnapshot"],before[0])
        self.assertEqual(explicit["body"]["headDigest"],plan.hash_snapshot(before[0]["data"]))
        returned=v2.export(self.dst,self.bk,self.pins,explicit,selected["targetSnapshot"],REPO,confirmation=self.confirm,now=1006)
        receipt=v2.import_resident(self.src,self.ak,self.pins,returned,REPO,confirmation=self.confirm,now=1007)
        self.assertEqual(v2.import_resident(self.src,self.ak,self.pins,returned,REPO,confirmation=self.confirm,now=1008),receipt)
        # The next ownership generation returns through the live frame API.
        stamp=time.time()
        self.prune_refund_departure(self.dst,stamp-2)
        self.save(self.src,lambda d:None,stamp-1)
        selection=v2.select_offer(self.dst,self.bk,self.a,self.read(self.src),"6"*64,REPO,confirmation=self.confirm,now=stamp,allow_returns=True)
        self.assertEqual(selection["offer"]["body"]["returnOf"],cap.next_reference(returned))
        capsule=v2.export(self.src,self.ak,self.pins,selection["offer"],selection["targetSnapshot"],REPO,confirmation=self.confirm,now=stamp)
        runtime=self.root/"archived-return-runtime";runtime.mkdir(mode=0o700)
        cfg=self.root/"archived-return-config.json"
        atomic_private(cfg,tx.canonical({"version":2,"confirmation":self.confirm,"identityRoot":str(self.root/"b"),
            "peerCertificate":tls.certificate(self.root/"a")[3].read_text(),"worldRoot":str(self.dst)}))
        env={"NEONOCEAN_SHARED_V2_FRAME":"1","NEONOCEAN_RUNTIME_DIR":str(runtime),"NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(cfg)}
        with patch.dict(os.environ,env,clear=True):
            self.assertTrue(frame.enqueue(runtime,{"kind":"import","capsule":capsule}))
            base=self.read(self.dst)["snapshotId"]
            candidate=frame.plan(self.dst,runtime,cfg,base,REPO)
            self.assertEqual(candidate["data"]["world"]["creatures"][0]["uuid"],UID)
            result=frame.commit(self.dst,runtime,cfg,base,REPO)
            self.assertTrue(result["ok"])
        home=self.read(self.dst);away=self.read(self.src)
        self.assertEqual(home["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(plan.totals(home["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(plan.totals(away["data"]),{"digest":0,"gut":0,"body":0})
        self.assertEqual(v2.import_resident(self.dst,self.bk,self.pins,capsule,REPO,confirmation=self.confirm,now=stamp+1),
                         candidate["event"]["receipt"])
        self.assertEqual([self.read(self.dst),self.read(self.src)],[home,away])

    def test_return_archive_corruption_blocks_offer_and_credit(self):
        original=self.export(self.offer());self.arrival(original)
        self.prune_refund_departure(self.src,1004)
        selection=v2.select_offer(self.src,self.ak,self.b,self.read(self.dst),"5"*64,REPO,confirmation=self.confirm,now=1006,allow_returns=True)
        returned=v2.export(self.dst,self.bk,self.pins,selection["offer"],selection["targetSnapshot"],REPO,confirmation=self.confirm,now=1006)
        with sqlite3.connect(self.src/"world.sqlite3") as db:
            db.execute("UPDATE lineage_archive SET digest=? WHERE uuid=?",("0"*64,UID))
        before=[self.read(self.src),self.read(self.dst)]
        with self.assertRaisesRegex(ValueError,"archived departure unavailable"):
            v2.return_offer(self.src,self.ak,self.b,UID,"6"*64,REPO,confirmation=self.confirm,now=1007)
        with self.assertRaisesRegex(ValueError,"archived departure unavailable"):
            v2.import_resident(self.src,self.ak,self.pins,returned,REPO,confirmation=self.confirm,now=1007)
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)

    def test_imported_capsule_cannot_be_refused(self):
        capsule=self.export(self.offer());self.arrival(capsule)
        before=[self.read(self.src),self.read(self.dst)]
        with self.assertRaisesRegex(ValueError,"role conflict"):
            v2.refuse_resident(self.dst,self.bk,self.pins,capsule,confirmation=self.confirm,now=1004)
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)

    def test_frame_refusal_refund_and_terminal_cycle(self):
        self.run_frame_refusal_cycle(False)

    def test_later_generation_frame_refusal_refund_and_terminal_cycle(self):
        self.run_frame_refusal_cycle(True)

    def run_frame_refusal_cycle(self,later):
        import os
        import ipaddress
        import threading
        from services import shared_v2_frame as frame, shared_v2_link as link, shared_tls as tls, shared_transaction as tx
        from services.shared_independent_release import atomic_private
        from deployment.shared_v2_delivery import advance_completed_cycle
        offered=self.offer();capsule=self.export(offered)
        worlds=(self.src,self.dst);names=("a","b");opening=self.before[1]
        if later:
            self.arrival(capsule)
            self.save(self.src,lambda d:d["world"].update(elapsed=300),1004)
            self.save(self.dst,lambda d:d["world"].update(elapsed=301),1004)
            opening=self.read(self.src)
            offered=v2.return_offer(self.src,self.ak,self.b,UID,"5"*64,REPO,confirmation=self.confirm,now=1005)
            capsule=v2.export(self.dst,self.bk,self.pins,offered,opening,REPO,confirmation=self.confirm,now=1005)
            worlds=(self.dst,self.src);names=("b","a")
        # Emulate the running engine flushing the current head before the
        # refund frame. Preserve the ancient offer for expiry coverage.
        import time
        self.prune_refund_departure(worlds[0],time.time()-2)
        certs=[tls.certificate(self.root/x)[3].read_text() for x in names]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        source=link.Endpoint(worlds[0],self.root/names[0],tls.Trust([certs[1]]),offered,net,REPO,confirmation=self.confirm)
        target=link.Endpoint(worlds[1],self.root/names[1],tls.Trust([certs[0]]),offered,net,REPO,confirmation=self.confirm)
        bundle={"offer":offered,"targetSnapshot":opening}
        path=self.root/"refund-bundle.json";atomic_private(path,tx.canonical(bundle))
        def apply(index,request):
            world=worlds[index];base=self.read(world)["snapshotId"]
            runtime=self.root/("refund-runtime-"+str(index));runtime.mkdir(mode=0o700,exist_ok=True)
            cfg=self.root/("refund-config-"+str(index)+".json")
            atomic_private(cfg,tx.canonical({"version":2,"confirmation":self.confirm,"identityRoot":str(self.root/names[index]),"peerCertificate":certs[1-index],"worldRoot":str(world)}))
            env={"NEONOCEAN_SHARED_V2_FRAME":"1","NEONOCEAN_RUNTIME_DIR":str(runtime),"NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(cfg)}
            with patch.dict(os.environ,env,clear=True):
                self.assertTrue(frame.enqueue(runtime,request))
                candidate=frame.plan(world,runtime,cfg,base,REPO)
                result=frame.commit(world,runtime,cfg,base,REPO)
                self.assertTrue(result["ok"])
                self.assertEqual(self.read(world)["snapshotId"],result["snapshotId"])
                (runtime/"v2-frame-request.json").unlink()
                return candidate,result
        before=self.read(worlds[1])
        # Explicit policy chooses refusal rather than ordinary import of an
        # expired, already committed capsule at the current generation.
        probe_runtime=self.root/"refusal-probe-runtime";probe_runtime.mkdir(mode=0o700)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener=link.Listener(source,"127.0.0.1",0)
            thread=threading.Thread(target=listener.serve,daemon=True);thread.start()
            try:
                target.tick("127.0.0.1",listener.port,frame_runtime=probe_runtime)
                self.assertEqual(frame.read_private(probe_runtime/"v2-frame-request.json",frame.REQUEST_LIMIT)["kind"],"import")
                (probe_runtime/"v2-frame-request.json").unlink()
                target.tick("127.0.0.1",listener.port,frame_runtime=probe_runtime,refuse_expired=True)
                request=frame.read_private(probe_runtime/"v2-frame-request.json",frame.REQUEST_LIMIT)
                self.assertEqual(request,{"kind":"refuse","capsule":capsule})
                self.assertEqual(self.read(worlds[1]),before)
            finally:listener.close();thread.join(7)
        candidate,result=apply(1,request)
        self.assertEqual(candidate["data"],before["data"])
        self.assertEqual(target.state()["phase"],"refused")
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listeners=[link.Listener(x,"127.0.0.1",0) for x in (source,target)]
            threads=[threading.Thread(target=x.serve,daemon=True) for x in listeners]
            for t in threads:t.start()
            try:
                cycle={"cycleOffers":True,"selectedBundlePath":str(path),"peerAddress":"127.0.0.1","peerPort":listeners[0].port}
                with self.assertRaises((OSError,EOFError,ValueError)):
                    advance_completed_cycle(target,cycle,net,{},"refused")
                proof=source.fetch_refusal("127.0.0.1",listeners[1].port)
                apply(0,{"kind":"refund","capsule":capsule,"proof":proof})
                home=self.read(worlds[0])
                self.assertEqual(source.state()["phase"],"refunded")
                self.assertEqual(home["data"]["world"]["creatures"][0]["uuid"],UID)
                self.assertEqual(plan.totals(home["data"]),{"digest":2,"gut":3,"body":12.5})
                self.assertTrue(advance_completed_cycle(target,cycle,net,{},"refused"))
                self.assertFalse(path.exists())
                candidate,result=apply(0,{"kind":"refund","capsule":capsule,"proof":proof})
                self.assertIsNone(candidate["data"]);self.assertFalse(result["changed"])
                self.assertEqual(self.read(worlds[0]),home)
            finally:
                for listener,t in zip(listeners,threads): listener.close();t.join(7)

    def test_two_delivery_processes_bootstrap_and_migrate_without_phone(self):
        import os
        import socket
        import subprocess
        import sys
        import time
        from services import shared_v2_frame as frame, shared_tls as tls, shared_transaction as tx
        from services.shared_independent_release import atomic_private
        stamp=time.time()
        self.save(self.src,lambda d:None,stamp);self.save(self.dst,lambda d:None,stamp)
        certificates=[tls.certificate(self.root/x)[3].read_text() for x in ("a","b")]
        sockets=[socket.socket(),socket.socket()]
        try:
            for s in sockets:s.bind(("127.0.0.1",0))
            ports=[s.getsockname()[1] for s in sockets]
        finally:
            for s in sockets:s.close()
        workers=[];settings=[]
        # Loopback-only fixture substitution for the private-LAN address
        # classifier. Real TLS, subprocess entry point, durable cache and
        # frame writer remain unchanged.
        entry="import runpy;from services import shared_peer as p;p.private_endpoint=lambda address,network: address if address=='127.0.0.1' else (_ for _ in ()).throw(ValueError('loopback fixture'));runpy.run_module('deployment.shared_v2_delivery',run_name='__main__')"
        try:
            for i,world in enumerate((self.src,self.dst)):
                runtime=self.root/("process-runtime-"+str(i));runtime.mkdir(mode=0o700)
                fc=self.root/("process-frame-"+str(i)+".json");dc=self.root/("process-delivery-"+str(i)+".json")
                atomic_private(fc,tx.canonical({"version":2,"confirmation":self.confirm,"identityRoot":str(self.root/("a","b")[i]),"peerCertificate":certificates[1-i],"worldRoot":str(world)}))
                common={"version":2,"network":"127.0.0.0/24","address":"127.0.0.1","port":ports[i],"peerAddress":"127.0.0.1","peerPort":ports[1-i],"cycleOffers":False}
                role={"discoverOfferPath":str(self.root/"process-offer.json"),"publishSourceSnapshot":True,"fetchTargetSnapshot":True} if i==0 else {"selectedBundlePath":str(self.root/"process-bundle.json"),"fetchSourceSnapshot":True,"publishTargetSnapshot":True}
                atomic_private(dc,tx.canonical({**common,**role}))
                env={k:v for k,v in os.environ.items() if not k.startswith("NEONOCEAN_")}
                env.update(NEONOCEAN_SHARED_V2_FRAME="1",NEONOCEAN_RUNTIME_DIR=str(runtime),NEONOCEAN_SHARED_V2_FRAME_CONFIG=str(fc))
                settings.append((world,runtime,fc,dc,env))
            def start(i):
                world,runtime,fc,dc,env=settings[i]
                log=(self.root/("process-"+str(i)+".log")).open("ab")
                try:return subprocess.Popen([sys.executable,"-c",entry,"--master",str(world),"--world",str(world),"--runtime",str(runtime),"--frame-config",str(fc),"--delivery-config",str(dc)],cwd=REPO,env=env,stdout=log,stderr=subprocess.STDOUT)
                finally:log.close()
            workers=[start(0),start(1)]
            deadline=time.monotonic()+45
            while time.monotonic()<deadline:
                for i,(world,runtime,fc,dc,env) in enumerate(settings):
                    if workers[i].poll() is not None: workers[i]=start(i)
                    request=runtime/"v2-frame-request.json"
                    if request.exists():
                        base=self.read(world)["snapshotId"]
                        with patch.dict(os.environ,env,clear=True):
                            frame.plan(world,runtime,fc,base,REPO)
                            result=frame.commit(world,runtime,fc,base,REPO)
                        request.unlink()
                        self.assertTrue(result["ok"])
                if (not self.read(self.src)["data"]["world"]["creatures"] and
                        len(self.read(self.dst)["data"]["world"]["creatures"])==1):
                    offer=frame.read_private(self.root/"process-offer.json",frame.REQUEST_LIMIT)
                    if (v2.directory(self.src)/("v2-delivery-"+offer["body"]["id"]+".json")).exists():break
                time.sleep(.1)
            else: self.fail("automatic delivery deadline: "+str([(self.root/("process-"+str(i)+".log")).read_text()[-1500:] for i in range(2)]))
            self.assertEqual(self.read(self.dst)["data"]["world"]["creatures"][0]["uuid"],UID)
            self.assertEqual(plan.totals(self.read(self.dst)["data"]),{"digest":2,"gut":3,"body":12.5})
            self.assertEqual(plan.totals(self.read(self.src)["data"]),{"digest":0,"gut":0,"body":0})
        finally:
            for worker in workers:
                if worker.poll() is None:worker.terminate()
            for worker in workers:
                try:worker.wait(timeout=8)
                except subprocess.TimeoutExpired:worker.kill();worker.wait()

    def test_owner_audit_verifies_history_signatures_and_local_refund_without_mutation(self):
        from services.shared_v2_audit import inspect
        capsule=self.export(self.offer())
        before=[self.read(self.src),self.read(self.dst)]
        audit=inspect(self.src,self.pins)
        self.assertEqual(audit["subjects"],[{"uuid":UID,"generation":0,"lastRole":"export","localStatus":"departed"}])
        self.assertFalse(audit["events"][0]["deliveryConfirmed"])
        self.assertFalse(audit["writes"]);self.assertFalse(audit["recoveryAllowed"])
        with self.assertRaisesRegex(ValueError,"signature"):
            inspect(self.src,{})
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)
        proof=v2.refuse_resident(self.dst,self.bk,self.pins,capsule,confirmation=self.confirm,now=1002)
        v2.refund_resident(self.src,self.ak,self.pins,capsule,proof,REPO,confirmation=self.confirm,now=1003)
        before=[self.read(self.src),self.read(self.dst)]
        source,target=(inspect(path,self.pins) for path in (self.src,self.dst))
        self.assertEqual(source["subjects"],[{"uuid":UID,"generation":1,"lastRole":"refund","localStatus":"live"}])
        self.assertEqual(target["subjects"],[{"uuid":UID,"generation":0,"lastRole":"refusal","localStatus":"refused"}])
        self.assertEqual(len(source["events"]),2)
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)
        plain=self.root/"ordinary"
        s=WorldStore(plain)
        try: s.save(data(False),now=1000)
        finally:s.close()
        with self.assertRaisesRegex(ValueError,"requires enrollment"): inspect(plain,{})
        self.assertFalse(v2.directory(plain).exists())

    def test_receipt_recovery_over_observation_port_without_transfer_lane(self):
        import ipaddress
        import threading
        from services import shared_escrow_recovery as recovery, shared_peer as peer
        from services import shared_tls as tls, shared_runtime as runtime, shared_settlement as settlement
        offer=self.offer();capsule=self.export(offer)
        src_scope=Worlds(self.src).context();dst_scope=Worlds(self.dst).context()
        net=ipaddress.IPv4Network("192.168.1.0/24")
        _,desc=runtime.project(self.read(self.dst),REPO,1001)
        donor_trust=tls.Trust([tls.certificate(self.root/"b")[3].read_text()])
        target_trust=tls.Trust([tls.certificate(self.root/"a")[3].read_text()])
        policy=self.root/"policy.json"
        receipt_path=v2.directory(self.src)/("v2-delivery-"+self.id+".json")
        with patch.object(peer,"private_endpoint",return_value="127.0.0.1"):
            server=peer.Server(self.root/"b",target_trust,"127.0.0.1",net,desc,
                               ordered=True,receipt_scope=(self.dst,dst_scope))
            worker=threading.Thread(target=server.serve,daemon=True);worker.start()
            def recover():
                return recovery.recover_receipt(self.src,src_scope,self.root/"a",donor_trust,
                    net,"127.0.0.1",server.port,policy,lambda:True)
            try:
                before=self.read(self.src)
                self.assertFalse(recover())
                self.assertFalse(receipt_path.exists())
                receipt=self.arrival(capsule)
                target=self.read(self.dst)
                self.assertTrue(recover())
                self.assertEqual(settlement.private_read(receipt_path),receipt)
                self.assertEqual(self.read(self.src),before)
                self.assertEqual(self.read(self.dst),target)
                self.assertFalse(recover())
                self.assertIsNone(recovery.pending(self.src,self.ak,self.pins,self.b,"resident"))
                self.assertFalse(server.sessions.rows)
            finally:
                server.close();worker.join(7)

    def test_owner_audit_validates_delivery_receipt_signature(self):
        import ipaddress
        from services import shared_v2_link as link, shared_tls as tls
        from services.shared_v2_audit import inspect
        from services.shared_independent_release import atomic_private
        from services.shared_transaction import canonical
        offer=self.offer();capsule=self.export(offer);receipt=self.arrival(capsule)
        source=link.Endpoint(self.src,self.root/"a",tls.Trust([tls.certificate(self.root/"b")[3].read_text()]),offer,
                             ipaddress.IPv4Network("192.168.1.0/24"),REPO,confirmation=self.confirm)
        self.assertEqual(source.state(ack=receipt)["phase"],"delivered")
        self.assertTrue(inspect(self.src,self.pins)["events"][0]["deliveryConfirmed"])
        path=v2.directory(self.src)/("v2-delivery-"+self.id+".json")
        bad=deepcopy(receipt);bad["proof"]="0"*128
        atomic_private(path,canonical(bad))
        with self.assertRaisesRegex(ValueError,"signature"): inspect(self.src,self.pins)

    def test_configured_escrow_listener_rejects_other_lan_sources_before_tls(self):
        import ipaddress
        import socket
        import threading
        from services import shared_v2_link as link, shared_tls as tls
        offered=self.offer();capsule=self.export(offered)
        certs=[tls.certificate(self.root/x)[3].read_text() for x in ("a","b")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        source=link.Endpoint(self.src,self.root/"a",tls.Trust([certs[1]]),offered,net,REPO,confirmation=self.confirm)
        target=link.Endpoint(self.dst,self.root/"b",tls.Trust([certs[0]]),offered,net,REPO,confirmation=self.confirm)
        before=[self.read(self.src),self.read(self.dst)]
        attackers=[]
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener=link.Listener(source,"127.0.0.1",0,peer_address="127.0.0.1")
            thread=threading.Thread(target=listener.serve,daemon=True);thread.start()
            try:
                for _ in range(12):
                    raw=socket.socket();raw.settimeout(.5);attackers.append(raw)
                    raw.bind(("127.0.0.2",0))
                    try:raw.connect(("127.0.0.1",listener.port))
                    except OSError:pass
                # Unauthorized idle TCP sockets must not occupy the only
                # escrow TLS worker. Actual pinned mutual TLS still applies.
                self.assertEqual(target.pull("127.0.0.1",listener.port),capsule)
                self.assertEqual([self.read(self.src),self.read(self.dst)],before)
            finally:
                for raw in attackers:raw.close()
                listener.close();thread.join(7)

    def test_authoritative_debit_denies_model_mode_clock_and_resource_mismatch(self):
        from services import shared_runtime as runtime
        from shutil import copyfile
        before=[self.read(self.src),self.read(self.dst)]
        # Construct genuine signed offers from a different committed target
        # descriptor, rather than corrupting a signature to test admission.
        mutations=(("mode",lambda d:d["life"].update(mode="pet")),
                   ("clock",lambda d:d["life"].update(time_scale=7)),
                   ("model",lambda d:d.update(foodWebRevision=2)))
        for name,mutate in mutations:
            with self.subTest(name=name):
                altered=deepcopy(before[1]);mutate(altered["data"])
                offered=cap.offer(altered,REPO,self.bk,cap.scope(self.b,"legacy",v2.directory(self.dst).name.removeprefix(".neonocean-shared-quarantine-")),self.a,UID,self.id,1001)
                with self.assertRaisesRegex(ValueError,"source descriptor"):
                    v2.export(self.src,self.ak,self.pins,offered,altered,REPO,confirmation=self.confirm,now=1001)
                self.assertEqual([self.read(self.src),self.read(self.dst)],before)
        repo=self.root/"other-resources";folder=repo/"godot"/"data";folder.mkdir(parents=True)
        for name in runtime.CATALOGS:copyfile(REPO/"godot"/"data"/name,folder/name)
        path=folder/runtime.CATALOGS[0];path.write_bytes(path.read_bytes()+b"\n")
        offered=v2.offer(self.dst,self.bk,self.a,UID,self.id,repo,confirmation=self.confirm,now=1001)
        with self.assertRaisesRegex(ValueError,"source descriptor"):
            v2.export(self.src,self.ak,self.pins,offered,before[1],REPO,confirmation=self.confirm,now=1001)
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)

    def test_72_hour_logical_clock_escrow_soak_preserves_single_resident_and_mass(self):
        """Accelerated storage/protocol soak, not 72h of native ecology ticks."""
        from services.shared_v2_audit import inspect
        offer=self.offer();capsule=self.export(offer)
        arrival=self.arrival(capsule)
        owner=1
        worlds=(self.src,self.dst);keys_by_world=(self.ak,self.bk);ids=(self.a,self.b)
        capsules=[(owner,capsule,arrival)]
        expected={"digest":2,"gut":3,"body":12.5}
        for hour in range(6,73,6):
            stamp=1004+hour*3600
            for world in worlds:
                def advance(d):
                    d["world"]["elapsed"]+=21600
                    d["life"]["clock"]+=21600
                    d["ecology"]["clock"]+=21600
                self.save(world,advance,stamp)
                Worlds(world).renew_activation()
            # Replay all historical arrivals after ordinary snapshot retention
            # advances. An old receipt must never recreate the subject.
            for dest,old_capsule,old_receipt in capsules:
                self.assertEqual(v2.import_resident(worlds[dest],keys_by_world[dest],self.pins,
                    old_capsule,REPO,confirmation=self.confirm,now=stamp+1),old_receipt)
            if hour%24==0:
                dest=1-owner
                opening=self.read(worlds[dest])
                offered=v2.return_offer(worlds[dest],keys_by_world[dest],ids[owner],UID,format(hour,"064x"),
                    REPO,confirmation=self.confirm,now=stamp+1)
                capsule=v2.export(worlds[owner],keys_by_world[owner],self.pins,offered,opening,REPO,
                    confirmation=self.confirm,now=stamp+1)
                self.assertTrue(all(not self.read(w)["data"]["world"]["creatures"] for w in worlds))
                self.assertEqual(capsule["body"]["mass"],expected)
                receipt=v2.import_resident(worlds[dest],keys_by_world[dest],self.pins,capsule,REPO,
                    confirmation=self.confirm,now=stamp+2)
                capsules.append((dest,capsule,receipt));owner=dest
            snapshots=[self.read(w)["data"] for w in worlds]
            self.assertEqual([c["uuid"] for d in snapshots for c in d["world"]["creatures"]],[UID])
            self.assertEqual({k:sum(plan.totals(d)[k] for d in snapshots) for k in expected},expected)
            for i,world in enumerate(worlds):
                audit=inspect(world,self.pins)
                self.assertEqual(audit["subjects"][0]["localStatus"],"live" if i==owner else "departed")
        self.assertEqual(len(capsules),4)
        self.assertEqual(cap.generation(capsules[-1][1]["body"]["offer"]["body"]),3)

    def test_later_generation_refusal_refund_requires_latest_export_and_preserves_history(self):
        from services.shared_v2_audit import inspect
        original=self.offer();out=self.export(original);receipt=self.arrival(out)
        self.save(self.src,lambda d:d["world"].update(elapsed=300),1004)
        self.save(self.dst,lambda d:d["world"].update(elapsed=301),1004)
        target=self.read(self.src)
        offered=v2.return_offer(self.src,self.ak,self.b,UID,"5"*64,REPO,confirmation=self.confirm,now=1005)
        capsule=v2.export(self.dst,self.bk,self.pins,offered,target,REPO,confirmation=self.confirm,now=1005)
        proof=v2.refuse_resident(self.src,self.ak,self.pins,capsule,confirmation=self.confirm,now=1006)
        self.assertEqual(v2.refuse_resident(self.src,self.ak,self.pins,capsule,confirmation=self.confirm,now=1007),proof)
        with self.assertRaises(ValueError):
            v2.import_resident(self.src,self.ak,self.pins,capsule,REPO,confirmation=self.confirm,now=1007)
        # A refusal from the wrong transaction cannot settle this escrow.
        with self.assertRaises(ValueError):
            v2.refund_resident(self.dst,self.bk,self.pins,out,proof,REPO,confirmation=self.confirm,now=1007)
        self.assertEqual(v2.refund_resident(self.dst,self.bk,self.pins,capsule,proof,REPO,confirmation=self.confirm,now=1007),proof)
        after=[self.read(self.src),self.read(self.dst)]
        self.assertEqual(v2.refund_resident(self.dst,self.bk,self.pins,capsule,proof,REPO,confirmation=self.confirm,now=1008),proof)
        self.assertEqual(self.arrival(out,1008),receipt)
        self.assertEqual([self.read(self.src),self.read(self.dst)],after)
        self.assertFalse(after[0]["data"]["world"]["creatures"])
        self.assertEqual(after[1]["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertEqual(plan.totals(after[1]["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(inspect(self.src,self.pins)["subjects"][0]["lastRole"],"refusal")
        self.assertEqual(inspect(self.dst,self.pins)["subjects"][0],{"uuid":UID,"generation":2,"lastRole":"refund","localStatus":"live"})
        with self.assertRaisesRegex(ValueError,"terminal refund"):
            v2.return_offer(self.src,self.ak,self.b,UID,"6"*64,REPO,confirmation=self.confirm,now=1009)

    def test_owner_audit_departed_lineage_archive_is_checked_after_pruning(self):
        from services.shared_v2_audit import inspect
        capsule=self.export(self.offer())
        self.arrival(capsule)
        def archive(d): d["archiveCandidates"]=[UID]
        self.save(self.src,archive,1004)
        def prune(d):
            d["archiveCandidates"]=[]
            del d["life"]["lineage"][UID]
        self.save(self.src,prune,1005)
        before=[self.read(self.src),self.read(self.dst)]
        self.assertNotIn(UID,before[0]["data"]["life"]["lineage"])
        report=inspect(self.src,self.pins)
        self.assertEqual(report["subjects"][0]["localStatus"],"departed")
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)
        with sqlite3.connect(self.src/"world.sqlite3") as db:
            db.execute("UPDATE lineage_archive SET digest='bad' WHERE uuid=?",(UID,))
        with self.assertRaisesRegex(ValueError,"archived lineage integrity"):
            inspect(self.src,self.pins)

    def test_migrated_death_is_irreversible_through_archive_and_replay(self):
        from services.shared_v2_audit import inspect
        capsule=self.export(self.offer());receipt=self.arrival(capsule)
        live=deepcopy(self.read(self.dst)["data"])
        def die(d):
            d["world"]["creatures"]=[]
            d["life"]["lineage"][UID].update(death_at=123,death_cause="predation",age_at_death=315576000)
            d["archiveCandidates"]=[UID]
        self.save(self.dst,die,1004)
        dead=self.read(self.dst)
        with self.assertRaisesRegex(ValueError,"resurrection"):
            self.save(self.dst,lambda d:d.update(deepcopy(live)),1005)
        with self.assertRaisesRegex(ValueError,"death evidence"):
            self.save(self.dst,lambda d:d["life"]["lineage"][UID].update(death_cause="age"),1005)
        self.assertEqual(self.read(self.dst),dead)
        def prune(d):
            d["archiveCandidates"]=[]
            del d["life"]["lineage"][UID]
        self.save(self.dst,prune,1006)
        saved=self.read(self.dst)
        self.assertEqual(inspect(self.dst,self.pins)["subjects"][0]["localStatus"],"dead")
        self.assertEqual(self.arrival(capsule,1007),receipt)
        self.assertEqual(self.read(self.dst),saved)
        with self.assertRaisesRegex(ValueError,"resurrection"):
            self.save(self.dst,lambda d:d.update(deepcopy(live)),1008)
        with self.assertRaisesRegex(ValueError,"death evidence"):
            self.save(self.dst,lambda d:d["life"]["lineage"].update({UID:deepcopy(live["life"]["lineage"][UID])}),1008)
        self.assertEqual(self.read(self.dst),saved)

    def test_health_history_is_carried_and_audited_without_cross_owner_damage(self):
        from services.shared_v2_audit import inspect,health_history
        history={"damage":{"combat":3.0},"burden":{"combat":2.0},"recovery":1.0,"last":"combat"}
        self.save(self.src,lambda d:d["world"]["creatures"][0].update(health_history=deepcopy(history)),1001)
        offer=self.offer()
        capsule=v2.export(self.src,self.ak,self.pins,offer,self.before[1],REPO,confirmation=self.confirm,now=1002)
        self.arrival(capsule)
        self.assertEqual(self.read(self.dst)["data"]["world"]["creatures"][0]["health_history"],history)
        before=[self.read(self.src),self.read(self.dst)]
        a,b=(inspect(path,self.pins) for path in (self.src,self.dst))
        self.assertEqual(a["healthEvidence"][0]["history"],history)
        self.assertEqual([x["kind"] for x in b["healthEvidence"]],["import","current"])
        self.assertTrue(all(x["history"]==history for x in b["healthEvidence"]))
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)
        with self.assertRaisesRegex(ValueError,"counter"):
            health_history({"health_history":{**history,"burden":{"combat":101}}})

    def test_automatic_return_selection_binds_latest_prior_owner_and_preserves_ledger(self):
        original=self.offer();capsule=self.export(original);self.arrival(capsule)
        before=[self.read(self.src),self.read(self.dst)]
        id="7"*64
        self.assertIsNone(v2.select_offer(self.src,self.ak,self.b,before[1],id,REPO,confirmation=self.confirm,now=1004))
        self.assertIsNone(v2.select_offer(self.src,self.ak,"0"*64,before[1],id,REPO,confirmation=self.confirm,now=1004,allow_returns=True))
        store=WorldStore(self.dst,readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.owner_scope(store,Worlds(self.dst).context(),self.bk)
            hints=v2.return_candidates(store,auth,self.a)
        finally: store.close()
        self.assertEqual(hints,{UID:cap.next_reference(capsule)})
        self.assertIsNone(v2.select_offer(self.src,self.ak,self.b,{**before[1],"returnCandidates":{}},id,REPO,
                          confirmation=self.confirm,now=1004,allow_returns=True))
        selected=v2.select_offer(self.src,self.ak,self.b,{**before[1],"returnCandidates":hints},id,REPO,confirmation=self.confirm,now=1004,allow_returns=True)
        offered=selected["offer"]
        self.assertEqual(offered["body"]["returnOf"],cap.next_reference(capsule))
        self.assertEqual(offered["body"]["targetActivation"],v2.target_activation(self.src))
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)
        returned=v2.export(self.dst,self.bk,self.pins,offered,selected["targetSnapshot"],REPO,confirmation=self.confirm,now=1004)
        v2.import_resident(self.src,self.ak,self.pins,returned,REPO,confirmation=self.confirm,now=1005)
        after=[self.read(self.src),self.read(self.dst)]
        self.assertEqual(after[0]["data"]["world"]["creatures"][0]["uuid"],UID)
        self.assertFalse(after[1]["data"]["world"]["creatures"])
        self.assertEqual(plan.totals(after[0]["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(plan.totals(after[1]["data"]),{"digest":0,"gut":0,"body":0})
        # The current original destination may now issue generation 2;
        # an old source snapshot cannot authorize a debit from an empty owner.
        second=v2.select_offer(self.dst,self.bk,self.a,after[0],"8"*64,REPO,confirmation=self.confirm,now=1006,allow_returns=True)
        self.assertEqual(second["offer"]["body"]["returnOf"],cap.next_reference(returned))
        self.assertEqual([self.read(self.src),self.read(self.dst)],after)

    def test_owner_leave_status_retains_unsettled_export_and_verifies_receipt(self):
        from services.shared_leave_status import summarize,query
        from services import shared_control, shared_v2_link as link, shared_tls as tls
        import ipaddress
        scope=Worlds(self.src).context()
        capsule=self.export(self.offer())
        before=[self.read(self.src),self.read(self.dst)]
        self.assertEqual(summarize(self.src,scope,self.pins),{"available":True,"pendingExports":1,
            "verifiedDeliveries":0,"refundedExports":0,"unverifiedReceipts":0})
        env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_SHARED_WORLD_MASTER":str(self.src),
             "NEONOCEAN_WORLD_MASTER":str(self.src),"NEONOCEAN_SHARED_POLICY":"test"}
        paused=shared_control.command(self.src,{"op":"shared_control_v1",**scope,"paused":True,"revision":0},scope,"owner",env)
        self.assertTrue(paused["paused"])
        self.assertEqual(query(self.src,scope,env)["pendingExports"],1)
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)
        receipt=self.arrival(capsule)
        source=link.Endpoint(self.src,self.root/"a",tls.Trust([tls.certificate(self.root/"b")[3].read_text()]),
                             capsule["body"]["offer"],ipaddress.IPv4Network("192.168.1.0/24"),REPO,confirmation=self.confirm)
        source.state(ack=receipt)
        self.assertEqual(summarize(self.src,scope,self.pins)["verifiedDeliveries"],1)
        self.assertEqual(summarize(self.src,scope,self.pins)["pendingExports"],0)
        # Without the historical peer pin the receipt is not confirmed.
        self.assertEqual(query(self.src,scope,env)["unverifiedReceipts"],1)
        self.assertEqual(query(self.src,scope,env)["pendingExports"],1)
        self.assertEqual(query(self.src,{**scope,"worldEpoch":scope["worldEpoch"]+1},env),{"available":False})

    def test_owner_leave_status_counts_committed_refund_not_pending(self):
        from services.shared_leave_status import summarize
        capsule=self.export(self.offer())
        proof=v2.refuse_resident(self.dst,self.bk,self.pins,capsule,confirmation=self.confirm,now=1002)
        v2.refund_resident(self.src,self.ak,self.pins,capsule,proof,REPO,confirmation=self.confirm,now=1003)
        self.assertEqual(summarize(self.src,Worlds(self.src).context(),self.pins),
            {"available":True,"pendingExports":0,"verifiedDeliveries":0,"refundedExports":1,"unverifiedReceipts":0})

    def test_paused_source_keeps_committed_capsule_and_requires_new_worker_revision(self):
        import ipaddress
        import threading
        from services import shared_control, shared_v2_link as link, shared_tls as tls
        from services.shared_leave_status import summarize
        offered=self.offer();capsule=self.export(offered)
        certs=[tls.certificate(self.root/x)[3].read_text() for x in ("a","b")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        target=link.Endpoint(self.dst,self.root/"b",tls.Trust([certs[0]]),offered,net,REPO,confirmation=self.confirm)
        scope=Worlds(self.src).context()
        env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_WORLD_MASTER":str(self.src),"NEONOCEAN_SHARED_POLICY":"test"}
        def change(paused,revision):
            return shared_control.command(self.src,{"op":"shared_control_v1",**scope,"paused":paused,"revision":revision},scope,"owner",env)
        def source():
            endpoint=link.Endpoint(self.src,self.root/"a",tls.Trust([certs[1]]),offered,net,REPO,confirmation=self.confirm)
            opening=shared_control.read(self.src)
            endpoint.policy_guard=lambda:shared_control.revision_allowed(self.src,opening)
            return endpoint
        old=source()
        before=[self.read(self.src),self.read(self.dst)]
        def pull(endpoint,expect):
            with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
                listener=link.Listener(endpoint,"127.0.0.1",0)
                thread=threading.Thread(target=listener.serve,daemon=True);thread.start()
                try:
                    if expect:
                        return target.pull("127.0.0.1",listener.port)
                    with self.assertRaises((OSError,EOFError,ValueError)):
                        target.pull("127.0.0.1",listener.port)
                finally: listener.close();thread.join(7)
        change(True,0)
        pull(old,False)
        self.assertEqual(summarize(self.src,scope,self.pins)["pendingExports"],1)
        self.assertEqual([self.read(self.src),self.read(self.dst)],before)
        change(False,1)
        pull(old,False)
        fresh=source()
        self.assertEqual(pull(fresh,True),capsule)
        receipt=self.arrival(capsule)
        self.assertEqual(fresh.state(ack=receipt)["phase"],"delivered")
        after=[self.read(self.src),self.read(self.dst)]
        self.assertEqual(self.arrival(capsule,1004),receipt)
        self.assertEqual([self.read(self.src),self.read(self.dst)],after)
        self.assertEqual(summarize(self.src,scope,self.pins)["pendingExports"],0)
        self.assertEqual(after[1]["data"]["world"]["creatures"][0]["uuid"],UID)

    def test_signed_horizontal_entry_uses_committed_edge_and_preserves_depth(self):
        def position(x):
            def change(d):
                c=d["world"]["creatures"][0]
                c["pos"]={"$vec2":[x,(c["spec"]["min_y"]+c["spec"]["max_y"])/2]}
            return change
        self.save(self.src,position(640),1001)
        self.assertIsNone(v2.select_offer(self.dst,self.bk,self.a,self.read(self.src),self.id,REPO,confirmation=self.confirm,now=1001,entry_side="left"))
        self.save(self.src,position(1250),1002)
        before=self.read(self.src)
        selected=v2.select_offer(self.dst,self.bk,self.a,before,self.id,REPO,confirmation=self.confirm,now=1002,entry_side="left")
        offered=selected["offer"]
        self.assertEqual(offered["body"]["entrySide"],"left")
        self.assertEqual(offered["body"]["targetActivation"],v2.target_activation(self.dst))
        self.assertEqual(self.read(self.src),before)
        wrong=deepcopy(offered);wrong["body"]["entrySide"]="right"
        with self.assertRaises(ValueError): cap.read_offer(wrong,self.pins)
        self.save(self.src,position(640),1003)
        old=[self.read(self.src),self.read(self.dst)]
        with self.assertRaisesRegex(ValueError,"facing edge"):
            v2.export(self.src,self.ak,self.pins,offered,selected["targetSnapshot"],REPO,confirmation=self.confirm,now=1003)
        self.assertEqual([self.read(self.src),self.read(self.dst)],old)
        self.save(self.src,position(1240),1004)
        y=self.read(self.src)["data"]["world"]["creatures"][0]["pos"]["$vec2"][1]
        capsule=v2.export(self.src,self.ak,self.pins,offered,selected["targetSnapshot"],REPO,confirmation=self.confirm,now=1004)
        receipt=self.arrival(capsule,1005)
        result=self.read(self.dst)
        resident=result["data"]["world"]["creatures"][0]
        self.assertEqual(resident["uuid"],UID)
        self.assertEqual(resident["pos"]["$vec2"],[24.0,y])
        self.assertEqual(plan.totals(result["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(self.arrival(capsule,1006),receipt)
        self.assertEqual(self.read(self.dst),result)
        opposite=deepcopy(resident);opposite["pos"]["$vec2"][0]=20
        self.assertEqual(cap.entry_position(opposite,"right")["$vec2"],[1256.0,y])
        opposite["pos"]["$vec2"][1]=721
        with self.assertRaises(ValueError):cap.entry_position(opposite,"right")


    def test_pursuit_handoff_selects_facing_prey_and_commits_only_resident(self):
        self.pursuit_handoff("seal")

    def test_pursuit_handoff_regional_gray_seal(self):
        self.pursuit_handoff("gray_seal")

    def pursuit_handoff(self,prey_species):
        from test_shared_boundary_encounter import BoundaryEncounterTests, OTHER
        from services.shared_ledger_gate import require_inventory
        a,b=BoundaryEncounterTests().pair("pursuit")
        from services.shared_boundary_encounter import pursuit_target
        self.assertIsNone(pursuit_target(a,b,UID,REPO,side="left",now=1001))
        b["data"]["world"]["creatures"][0]["spec"].update(id=prey_species,shape="seal")
        b["data"]["life"]["lineage"][OTHER]["species_id"]=prey_species
        source,target=self.root/"pursuit-source",self.root/"pursuit-target"
        for path,key,snapshot in ((source,self.ak,a),(target,self.bk,b)):
            store=WorldStore(path)
            try:
                snapshot["data"]["world"]["creatures"][0]["action"]="cruise"
                snapshot["data"]["world"]["creatures"][0]["satiety"]=70
                store.save(snapshot["data"],now=1000)
            finally: store.close()
            v2.enroll(path,key,confirmation=self.confirm)
        before=[self.read(source),self.read(target)]
        def select():
            return v2.select_offer(target,self.bk,self.a,self.read(source),self.id,REPO,
                confirmation=self.confirm,now=1001,entry_side="left",pursuit_only=True)
        selected=select()
        self.assertIsNotNone(selected)
        offered=selected["offer"]
        self.assertEqual(offered["body"]["pursuitTarget"],OTHER)
        self.assertEqual(offered["body"]["subject"],UID)
        mixed=v2.select_offer(target,self.bk,self.a,before[0],self.id,REPO,
            confirmation=self.confirm,now=1001,entry_side="left",ecology_cycle=True)
        self.assertEqual(mixed,selected)
        self.assertEqual([self.read(source),self.read(target)],before)
        from services.shared_boundary_encounter import pursuit_receiver_ready
        self.assertTrue(pursuit_receiver_ready(before[1],offered["body"],REPO,1001))
        blocked_target=deepcopy(before[1])
        blocked_target["data"]["world"]["creatures"][0]["combat_recover_until"]=blocked_target["data"]["ecology"]["clock"]+1
        self.assertFalse(pursuit_receiver_ready(blocked_target,offered["body"],REPO,1001))
        forged=deepcopy(offered);forged["body"]["pursuitTarget"]="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        with self.assertRaises(ValueError): cap.read_offer(forged,self.pins)
        self.save(source,lambda d:d["world"]["creatures"][0].update(satiety=95),1001)
        self.assertIsNone(select())
        blocked=[self.read(source),self.read(target)]
        with self.assertRaisesRegex(ValueError,"pursuit"):
            v2.export(source,self.ak,self.pins,offered,selected["targetSnapshot"],REPO,confirmation=self.confirm,now=1001)
        self.assertEqual([self.read(source),self.read(target)],blocked)
        self.save(source,lambda d:d["world"]["creatures"][0].update(satiety=70),1001)
        capsule=v2.export(source,self.ak,self.pins,offered,selected["targetSnapshot"],REPO,confirmation=self.confirm,now=1001)
        self.assertEqual(self.read(source)["data"]["world"]["creatures"],[])
        prey=deepcopy(self.read(target)["data"]["world"]["creatures"][0])
        # Prey can leave the seam after debit; complete ownership transfer
        # rather than hold mass hostage or apply remote injury.
        self.save(target,lambda d:d["world"]["creatures"][0].update(pos={"$vec2":[640,300]}),1002)
        prey["pos"]={"$vec2":[640,300]}
        receipt=v2.import_resident(target,self.bk,self.pins,capsule,REPO,confirmation=self.confirm,now=1003)
        arrived=self.read(target)
        self.assertEqual(v2.import_resident(target,self.bk,self.pins,capsule,REPO,confirmation=self.confirm,now=1004),receipt)
        self.assertEqual(arrived,self.read(target))
        rows={row["uuid"]:row for row in arrived["data"]["world"]["creatures"]}
        self.assertEqual(set(rows),{UID,OTHER})
        self.assertEqual(rows[OTHER],prey)
        self.assertEqual(rows[UID]["pos"]["$vec2"],[24,300])
        self.assertEqual(rows[UID]["action"],"cruise")
        self.assertNotIn("sharedRendezvous",rows[UID])
        for path in (source,target): require_inventory(self.read(path)["data"])
        self.assertEqual(plan.totals(arrived["data"]),{"digest":4,"gut":6,"body":25})


    def test_reverse_pursuit_real_store_handoff(self):
        from test_shared_boundary_encounter import BoundaryEncounterTests, OTHER
        from services import shared_boundary_encounter as encounter
        from services.shared_ledger_gate import require_inventory
        a,b=BoundaryEncounterTests().pair("pursuit")
        actor=a["data"]["world"]["creatures"][0];prey=b["data"]["world"]["creatures"][0]
        actor.update(pos={"$vec2":[40,300]},satiety=70,action="cruise")
        prey["spec"].update(id="seal",shape="seal")
        prey["pos"]={"$vec2":[1250,300]}
        b["data"]["life"]["lineage"][OTHER]["species_id"]="seal"
        self.assertEqual(encounter.pursuit_target(a,b,UID,REPO,side="right",now=1001),OTHER)
        self.assertIsNone(encounter.pursuit_target(a,b,UID,REPO,side="left",now=1001))
        source,target=self.root/"reverse-source",self.root/"reverse-target"
        for path,key,value in ((source,self.ak,a),(target,self.bk,b)):
            store=WorldStore(path)
            try: store.save(value["data"],now=1000)
            finally: store.close()
            v2.enroll(path,key,confirmation=self.confirm)
        before=[self.read(source),self.read(target)]
        selected=v2.select_offer(target,self.bk,self.a,before[0],self.id,REPO,
            confirmation=self.confirm,now=1001,entry_side="right",pursuit_only=True)
        self.assertIsNotNone(selected)
        self.assertEqual(selected["offer"]["body"]["pursuitTarget"],OTHER)
        self.assertEqual(selected["offer"]["body"]["entrySide"],"right")
        capsule=v2.export(source,self.ak,self.pins,selected["offer"],selected["targetSnapshot"],REPO,
            confirmation=self.confirm,now=1001)
        receipt=v2.import_resident(target,self.bk,self.pins,capsule,REPO,confirmation=self.confirm,now=1002)
        after=[self.read(source),self.read(target)]
        self.assertEqual(v2.import_resident(target,self.bk,self.pins,capsule,REPO,confirmation=self.confirm,now=1003),receipt)
        self.assertEqual([self.read(source),self.read(target)],after)
        self.assertFalse(after[0]["data"]["world"]["creatures"])
        rows={c["uuid"]:c for c in after[1]["data"]["world"]["creatures"]}
        self.assertEqual(rows[UID]["pos"]["$vec2"],[1256.0,300])
        self.assertEqual(rows[OTHER],before[1]["data"]["world"]["creatures"][0])
        for value in after: require_inventory(value["data"])
        self.assertEqual(plan.totals(after[1]["data"]),{"digest":4,"gut":6,"body":25})


    def test_resident_cold_history_keeps_return_generation_and_ota_digest(self):
        from services import shared_resource_archive as archive, shared_settlement as settlement
        offered=self.offer();capsule=self.export(offered)
        receipt=self.arrival(capsule)
        # The source keeps an unresolved export active until a verified
        # delivery receipt exists; the target's import can be cold.
        with patch.object(archive,"RESIDENT_THRESHOLD",1):
            self.save(self.src,lambda d:None,1004)
            self.save(self.dst,lambda d:None,1004)
            store=WorldStore(self.src,readonly=True)
            try:
                self.assertEqual(v2.resident_active_count(store.db),1)
                self.assertFalse(archive.present(store.db,archive.RESIDENT_TABLE))
            finally: store.close()
            from services.shared_v2_link import verify_receipt
            verify_receipt(receipt,capsule,offered["body"],self.pins)
            settlement.put_once(v2.directory(self.src),"v2-delivery-"+self.id+".json",receipt)
            store=WorldStore(self.src)
            try:
                anchor=v2.ota_anchor(self.src,store.db);log=v2.events(store.db)
                store.db.execute("BEGIN IMMEDIATE")
                self.assertEqual(archive.compact_residents(store.db,v2.TABLE,self.src),1)
                self.assertEqual(v2.events(store.db),log)
                self.assertEqual(v2.ota_anchor(self.src,store.db),anchor)
                store.db.rollback()
                self.assertEqual(v2.resident_active_count(store.db),1)
            finally: store.close()
            self.save(self.src,lambda d:None,1005)
            source_open=self.read(self.src)
            return_offer=v2.return_offer(self.src,self.ak,self.b,UID,"4"*64,REPO,confirmation=self.confirm,now=1006)
            returned=v2.export(self.dst,self.bk,self.pins,return_offer,source_open,REPO,confirmation=self.confirm,now=1006)
            v2.import_resident(self.src,self.ak,self.pins,returned,REPO,confirmation=self.confirm,now=1007)
            self.save(self.src,lambda d:None,1008)
            self.assertEqual(self.arrival(capsule,1008),receipt)
            self.assertEqual([c["uuid"] for c in self.read(self.src)["data"]["world"]["creatures"]],[UID])
            store=WorldStore(self.src,readonly=True)
            try:
                self.assertEqual(v2.latest_roles(v2.events(store.db))[UID],(1,"import"))
                self.assertEqual(v2.resident_active_count(store.db),0)
                self.assertEqual(v2.retained_kind(store.db,self.id),"export")
                self.assertEqual(len(list(v2.resident_subject_payloads(store.db,UID))),2)
            finally: store.close()


    def test_missing_invitation_recovered_from_committed_resident_and_historical_receipt(self):
        import ipaddress
        import threading
        from services import shared_escrow_recovery as recovery, shared_tls as tls, shared_v2_link as link
        from services import shared_settlement as settlement
        from deployment.shared_v2_delivery import recover_donor_offer, recover_receiver_offer
        offered=self.offer();capsule=self.export(offered)
        self.assertEqual(recovery.pending(self.src,self.ak,self.pins,self.b,"resident"),capsule)
        self.assertIsNone(recovery.pending(self.dst,self.bk,self.pins,self.a,"resident"))
        donor_cfg={"discoverOfferPath":str(self.root/"lost-offer.json")}
        donor_fc={"identityRoot":str(self.root/"a"),"peerCertificate":tls.certificate(self.root/"b")[3].read_text()}
        self.assertEqual(recover_donor_offer(self.src,donor_cfg,donor_fc,lambda:True,"resident"),offered)
        self.assertEqual(settlement.private_read(Path(donor_cfg["discoverOfferPath"])),offered)
        net=ipaddress.IPv4Network("192.168.1.0/24")
        receiver_fc={"identityRoot":str(self.root/"b"),"peerCertificate":tls.certificate(self.root/"a")[3].read_text()}
        endpoint=link.SnapshotEndpoint(self.src,self.root/"a",tls.Trust([donor_fc["peerCertificate"]]),net,lambda:True)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            server=link.Listener(endpoint,"127.0.0.1",0)
            worker=threading.Thread(target=server.serve,daemon=True);worker.start()
            try:
                receiver_cfg={"selectedBundlePath":str(self.root/"lost-bundle.json"),"fetchSourceSnapshot":True,
                              "peerAddress":"127.0.0.1","peerPort":server.port}
                self.assertEqual(recover_receiver_offer(receiver_cfg,net,receiver_fc,lambda:True,"resident"),offered)
                self.assertEqual(recover_receiver_offer(receiver_cfg,net,receiver_fc,lambda:True,"resident",master=self.dst),offered)
                self.assertIsNone(recovery.fetch(receiver_fc["identityRoot"],tls.Trust([receiver_fc["peerCertificate"]]),
                    net,"127.0.0.1",server.port,"resident",target_scope="0"*64))
                with self.assertRaisesRegex(ValueError,"target scope"):
                    recovery.read_payload(capsule,"resident",self.a,self.b,self.pins,target_scope="0"*64)
                self.assertFalse(Path(receiver_cfg["selectedBundlePath"]).exists())
                receipt=self.arrival(capsule)
                settlement.put_once(v2.directory(self.src),"v2-delivery-"+self.id+".json",receipt)
                self.assertIsNone(recover_receiver_offer(receiver_cfg,net,receiver_fc,lambda:True,"resident"))
                query={"kind":"escrow_delivered_v2","id":self.id,"digest":cap.hash_value(offered)}
                proof=recovery.historical(endpoint,query,"resident")
                self.assertEqual(cap.verify("delivered",proof,self.a,self.pins)["receiptDigest"],cap.hash_value(receipt))
                with self.assertRaises(ValueError): recovery.historical(endpoint,{**query,"digest":"0"*64},"resident")
                target=link.Endpoint(self.dst,self.root/"b",tls.Trust([receiver_fc["peerCertificate"]]),offered,net,REPO,confirmation=self.confirm)
                self.assertEqual(recovery.historical(target,{"kind":"escrow_query_v2","id":self.id,"digest":cap.hash_value(offered)},"resident")["payload"],receipt)
                self.assertEqual(target.confirm_delivered("127.0.0.1",server.port),proof)
            finally: server.close();worker.join(7)
        self.assertFalse(self.read(self.src)["data"]["world"]["creatures"])
        self.assertEqual(self.read(self.dst)["data"]["world"]["creatures"][0]["uuid"],UID)


    def test_live_receiver_admission_checks_current_capacity_without_mutation(self):
        offered=self.offer()
        before=self.read(self.dst)
        store=WorldStore(self.dst,readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.guard(self.dst,store.db)
            self.assertTrue(v2.receiver_admission(store,auth,offered["body"],REPO,now=1001))
            with patch.object(v2,"MAX_EVENTS",0):
                with self.assertRaisesRegex(ValueError,"history capacity"):
                    v2.receiver_admission(store,auth,offered["body"],REPO,now=1001)
            with self.assertRaisesRegex(ValueError,"owner or descriptor"):
                v2.receiver_admission(store,auth,{**offered["body"],"targetScope":"0"*64},REPO,now=1001)
        finally: store.close()
        self.assertEqual(self.read(self.dst),before)
        self.assertEqual(self.read(self.src),self.before[0])


    def onward_fixture(self):
        """A real committed A->B arrival and independent enrolled C."""
        capsule=self.export(self.offer())
        self.arrival(capsule)
        ck,c,cp=keys.device(self.root/"c")
        third=self.root/"third"
        store=WorldStore(third)
        try: store.save(data(False),now=1004)
        finally: store.close()
        v2.enroll(third,ck,confirmation=self.confirm)
        self.save(self.dst,lambda d:d["world"]["creatures"][0].update(pos={"$vec2":[1250,220]}),1004)
        pins={self.b:self.pins[self.b],c:cp}
        store=WorldStore(self.dst,readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.guard(self.dst,store.db)
            hints=v2.forward_candidates(store,auth,c)
            self.assertEqual(hints[UID]["generation"],1)
            self.assertEqual(hints[UID]["capsuleDigest"],cap.hash_value(capsule))
            self.assertEqual(v2.forward_candidates(store,auth,self.a),{})
        finally: store.close()
        source={**self.read(self.dst),"forwardCandidates":hints}
        selected=v2.select_offer(third,ck,self.b,source,"7"*64,REPO,confirmation=self.confirm,
                                 now=1005,entry_side="left",allow_forwards=True)
        self.assertIsNotNone(selected)
        self.assertEqual(selected["offer"]["body"]["forwardOf"],hints[UID])
        return third,ck,c,pins,source,selected

    def test_onward_three_owner_conservation_replay_and_immediate_return(self):
        third,ck,c,pins,source,selected=self.onward_fixture()
        offered=selected["offer"]
        before=self.read(self.dst)
        bad=deepcopy(offered["body"])
        bad["forwardOf"]["receiptDigest"]="0"*64
        with self.assertRaises(ValueError):
            v2.export(self.dst,self.bk,pins,cap.signed("offer",bad,ck),selected["targetSnapshot"],REPO,
                      confirmation=self.confirm,now=1005)
        self.assertEqual(self.read(self.dst),before)
        # A peer cannot ask the original owner to start a new generation.
        self.assertIsNone(v2.select_offer(self.src,self.ak,self.b,source,"6"*64,REPO,
                           confirmation=self.confirm,now=1005,entry_side="left",allow_forwards=True))
        from services import shared_v2_frame as frame
        store=WorldStore(self.dst,readonly=True)
        try:
            store.db.execute("BEGIN")
            _,event=frame.prepare(store,{"kind":"export","offer":offered,"targetSnapshot":selected["targetSnapshot"]},
                self.bk,pins,REPO,before["snapshotId"],1005)
        finally: store.close()
        capsule=v2.export(self.dst,self.bk,pins,offered,selected["targetSnapshot"],REPO,
                          confirmation=self.confirm,now=1005)
        self.assertEqual(capsule,event["capsule"])
        receipt=v2.import_resident(third,ck,pins,capsule,REPO,confirmation=self.confirm,now=1006)
        self.assertEqual(v2.import_resident(third,ck,pins,capsule,REPO,confirmation=self.confirm,now=1007),receipt)
        for path,expected in ((self.src,[]),(self.dst,[]),(third,[UID])):
            self.assertEqual([r["uuid"] for r in self.read(path)["data"]["world"]["creatures"]],expected)
        self.assertEqual(plan.totals(self.read(third)["data"]),{"digest":2,"gut":3,"body":12.5})
        for path,generation,role in ((self.src,0,"export"),(self.dst,1,"export"),(third,1,"import")):
            store=WorldStore(path,readonly=True)
            try:
                self.assertTrue(v2.guard(path,store.db))
                self.assertEqual(v2.latest_roles(v2.events(store.db))[UID],(generation,role))
            finally: store.close()
        returned=v2.return_offer(self.dst,self.bk,c,UID,"8"*64,REPO,confirmation=self.confirm,now=1008)
        returned_capsule=v2.export(third,ck,pins,returned,self.read(self.dst),REPO,confirmation=self.confirm,now=1008)
        v2.import_resident(self.dst,self.bk,pins,returned_capsule,REPO,confirmation=self.confirm,now=1009)
        self.assertEqual([r["uuid"] for r in self.read(self.dst)["data"]["world"]["creatures"]],[UID])
        self.assertEqual(self.read(third)["data"]["world"]["creatures"],[])
        self.assertEqual(self.read(self.src)["data"]["world"]["creatures"],[])
        # A's former B arrival is no longer B's latest committed arrival.
        # Do not create a stale return offer that the source cannot export.
        store=WorldStore(self.dst,readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.owner_scope(store,Worlds(self.dst).context(),self.bk)
            self.assertEqual(v2.return_candidates(store,auth,self.a),{})
            self.assertEqual(v2.return_candidates(store,auth,c),{UID:cap.next_reference(returned_capsule)})
        finally: store.close()
        current={**self.read(self.dst),"returnCandidates":{}}
        before=self.read(self.src)
        self.assertIsNone(v2.select_offer(self.src,self.ak,self.b,current,"6"*64,REPO,
                          confirmation=self.confirm,now=1010,allow_returns=True))
        self.assertEqual(self.read(self.src),before)
        # Complete the historical-owner return using exact prior signed legs.
        from services import shared_ownership_trail as trail, shared_settlement as settlement
        from services import shared_v2_frame as frame
        all_pins={**self.pins,**pins}
        settlement.put_once(v2.directory(self.dst),"v2-delivery-"+offered["body"]["id"]+".json",receipt)
        s=WorldStore(self.dst,readonly=True)
        try:
            s.db.execute("BEGIN");auth=v2.owner_scope(s,Worlds(self.dst).context(),self.bk)
            witnesses=trail.candidates(s,auth,self.a,all_pins)
            self.assertEqual(witnesses[UID]["generation"],3)
            self.assertEqual(len(witnesses[UID]["trail"]["legs"]),3)
            self.assertEqual(trail.candidates(s,auth,self.a,self.pins),{})
        finally: s.close()
        historical=v2.select_offer(self.src,self.ak,self.b,{**current,"returnCandidates":witnesses},"5"*64,REPO,
                                   confirmation=self.confirm,now=1010,allow_returns=True,historical_pins=all_pins)
        self.assertIsNotNone(historical)
        offer=historical["offer"]
        self.assertEqual(offer["body"]["returnOf"],witnesses[UID])
        bad=deepcopy(offer["body"]);bad["returnOf"]["trail"]["legs"][1]["receipt"]["proof"]="0"*128
        with self.assertRaises(ValueError):
            v2.export(self.dst,self.bk,self.pins,cap.signed("offer",bad,self.ak),historical["targetSnapshot"],REPO,
                      confirmation=self.confirm,now=1010)
        s=WorldStore(self.dst,readonly=True)
        try:
            s.db.execute("BEGIN")
            _,evt=frame.prepare(s,{"kind":"export","offer":offer,"targetSnapshot":historical["targetSnapshot"]},
                                self.bk,self.pins,REPO,self.read(self.dst)["snapshotId"],1010)
        finally:s.close()
        with self.assertRaisesRegex(ValueError,"intermediary not approved"):
            v2.export(self.dst,self.bk,self.pins,offer,historical["targetSnapshot"],REPO,confirmation=self.confirm,now=1010)
        final=v2.export(self.dst,self.bk,all_pins,offer,historical["targetSnapshot"],REPO,confirmation=self.confirm,now=1010)
        self.assertEqual(evt["capsule"],final)
        final_receipt=v2.import_resident(self.src,self.ak,self.pins,final,REPO,confirmation=self.confirm,now=1011)
        self.assertEqual(final_receipt,v2.import_resident(self.src,self.ak,self.pins,final,REPO,confirmation=self.confirm,now=1012))
        self.assertEqual(plan.totals(self.read(self.src)["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(self.read(self.dst)["data"]["world"]["creatures"],[])
        self.assertEqual(self.read(third)["data"]["world"]["creatures"],[])
        for root,role in ((self.src,"import"),(self.dst,"export")):
            s=WorldStore(root,readonly=True)
            try:
                self.assertTrue(v2.guard(root,s.db))
                self.assertEqual(v2.latest_roles(v2.events(s.db))[UID],(3,role))
            finally:s.close()

    def test_onward_refusal_refund_preserves_original_owner_tombstone(self):
        third,ck,c,pins,source,selected=self.onward_fixture()
        capsule=v2.export(self.dst,self.bk,pins,selected["offer"],selected["targetSnapshot"],REPO,
                          confirmation=self.confirm,now=1005)
        proof=v2.refuse_resident(third,ck,pins,capsule,confirmation=self.confirm,now=1006)
        self.assertEqual(v2.refund_resident(self.dst,self.bk,pins,capsule,proof,REPO,confirmation=self.confirm,now=1007),proof)
        self.assertEqual(v2.refund_resident(self.dst,self.bk,pins,capsule,proof,REPO,confirmation=self.confirm,now=1008),proof)
        with self.assertRaises(ValueError):
            v2.import_resident(third,ck,pins,capsule,REPO,confirmation=self.confirm,now=1008)
        self.assertEqual(plan.totals(self.read(self.dst)["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(self.read(self.src)["data"]["world"]["creatures"],[])
        self.assertEqual(self.read(third)["data"]["world"]["creatures"],[])
        for path,generation,role in ((self.dst,2,"refund"),(third,1,"refusal")):
            store=WorldStore(path,readonly=True)
            try:
                self.assertTrue(v2.guard(path,store.db))
                self.assertEqual(v2.latest_roles(v2.events(store.db))[UID],(generation,role))
            finally: store.close()


    def test_onward_snapshot_hints_require_explicit_pinned_publication(self):
        import ipaddress
        import threading
        import time
        from services import shared_v2_link as link, shared_tls as tls
        third,ck,c,pins,source,selected=self.onward_fixture()
        self.save(self.dst,lambda d:None,time.time())
        net=ipaddress.IPv4Network("192.168.1.0/24")
        trust_b=tls.Trust([tls.certificate(self.root/"c")[3].read_text()])
        trust_c=tls.Trust([tls.certificate(self.root/"b")[3].read_text()])
        endpoint=link.SnapshotEndpoint(self.dst,self.root/"b",trust_b,net,lambda:True)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            server=link.Listener(endpoint,"127.0.0.1",0)
            worker=threading.Thread(target=server.serve,daemon=True);worker.start()
            try:
                with self.assertRaises((OSError,EOFError,ValueError)):
                    link.fetch_source_snapshot(self.root/"c",trust_c,net,"127.0.0.1",server.port,allow_forwards=True)
                endpoint.publish_forward_candidates=True
                snap=link.fetch_source_snapshot(self.root/"c",trust_c,net,"127.0.0.1",server.port,allow_forwards=True)
                self.assertEqual(snap["forwardCandidates"][UID],selected["offer"]["body"]["forwardOf"])
                self.assertNotIn("returnCandidates",snap)
                extended=link.fetch_source_snapshot(self.root/"c",trust_c,net,"127.0.0.1",server.port,allow_forwards=True,return_hints=True)
                self.assertEqual(extended["returnCandidates"],{})
                self.assertEqual(extended["forwardCandidates"],snap["forwardCandidates"])
                legacy=link.fetch_source_snapshot(self.root/"c",trust_c,net,"127.0.0.1",server.port)
                self.assertNotIn("forwardCandidates",legacy)
            finally: server.close();worker.join(7)

    def test_generation_counter_no_longer_stops_at_31_and_reserves_refund(self):
        offer={"id":"a"*64,"returnOf":{"id":"b"*64,"capsuleDigest":"c"*64,"generation":32}}
        self.assertEqual(cap.generation(offer),32)
        offer["returnOf"]["generation"]=cap.MAX_GENERATION
        self.assertEqual(cap.generation(offer),2147483645)
        offer["returnOf"]["generation"]+=1
        with self.assertRaises(ValueError): cap.generation(offer)


    def test_refunded_founder_retries_same_refusing_peer_with_new_generation(self):
        first=self.export(self.offer())
        refused=v2.refuse_resident(self.dst,self.bk,self.pins,first,confirmation=self.confirm,now=1002)
        # The receiver may not authorize a fresh transaction until the
        # source has actually committed the refund and restored the resident.
        store=WorldStore(self.src,readonly=True)
        try: self.assertEqual(v2.retry_candidates(store,v2.guard(self.src,store.db),self.b),{})
        finally: store.close()
        v2.refund_resident(self.src,self.ak,self.pins,first,refused,REPO,confirmation=self.confirm,now=1003)
        self.save(self.src,lambda d:d["world"]["creatures"][0].update(pos={"$vec2":[1250,220]}),1004)
        def select(id,now):
            store=WorldStore(self.src,readonly=True)
            try:
                auth=v2.guard(self.src,store.db)
                hints=v2.retry_candidates(store,auth,self.b)
                self.assertEqual(v2.retry_candidates(store,auth,"f"*64),{})
            finally: store.close()
            snap={**self.read(self.src),"retryCandidates":hints}
            return v2.select_offer(self.dst,self.bk,self.a,snap,id,REPO,confirmation=self.confirm,
                                   now=now,entry_side="left",allow_forwards=True)
        for i in (0,1):
            stamp=1005+4*i
            bundle=select(str(i+5)*64,stamp)
            self.assertIsNotNone(bundle)
            offered=bundle["offer"];body=offered["body"]
            self.assertEqual(cap.generation(body),2+2*i)
            wrong=deepcopy(body);wrong["retryOf"]["refusalDigest"]="0"*64
            before=self.read(self.src)
            with self.assertRaises(ValueError):
                v2.export(self.src,self.ak,self.pins,cap.signed("offer",wrong,self.bk),bundle["targetSnapshot"],REPO,
                          confirmation=self.confirm,now=stamp)
            self.assertEqual(self.read(self.src),before)
            capsule=v2.export(self.src,self.ak,self.pins,offered,bundle["targetSnapshot"],REPO,confirmation=self.confirm,now=stamp)
            if i==0:
                refusal=v2.refuse_resident(self.dst,self.bk,self.pins,capsule,confirmation=self.confirm,now=stamp+1)
                v2.refund_resident(self.src,self.ak,self.pins,capsule,refusal,REPO,confirmation=self.confirm,now=stamp+2)
                self.save(self.src,lambda d:d["world"]["creatures"][0].update(pos={"$vec2":[1250,220]}),stamp+3)
            else:
                receipt=self.arrival(capsule,stamp+1)
                self.assertEqual(self.arrival(capsule,stamp+2),receipt)
        with self.assertRaises(ValueError): self.arrival(first,1012)
        self.assertEqual(self.read(self.src)["data"]["world"]["creatures"],[])
        self.assertEqual([c["uuid"] for c in self.read(self.dst)["data"]["world"]["creatures"]],[UID])
        self.assertEqual(plan.totals(self.read(self.dst)["data"]),{"digest":2,"gut":3,"body":12.5})
        for path,role in ((self.src,"export"),(self.dst,"import")):
            store=WorldStore(path,readonly=True)
            try:
                self.assertTrue(v2.guard(path,store.db))
                self.assertEqual(v2.latest_roles(v2.events(store.db))[UID],(4,role))
            finally: store.close()

    def test_historical_cancellation_requires_exact_original_signed_offer(self):
        import ipaddress
        import threading
        from services import shared_v2_link as link, shared_tls as tls, shared_escrow_recovery as recovery
        offered=self.offer()
        proof=v2.cancel_uncommitted_offer(self.src,self.ak,self.pins,offered,confirmation=self.confirm)
        replacement=v2.offer(self.dst,self.bk,self.a,UID,"2"*64,REPO,confirmation=self.confirm,now=1002)
        certs=[tls.certificate(self.root/x)[3].read_text() for x in ("a","b")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        donor=link.Endpoint(self.src,self.root/"a",tls.Trust([certs[1]]),replacement,net,REPO,confirmation=self.confirm)
        receiver=link.Endpoint(self.dst,self.root/"b",tls.Trust([certs[0]]),offered,net,REPO,confirmation=self.confirm)
        query={"kind":"escrow_cancelled_v2","id":self.id,"digest":cap.hash_value(offered),"offer":offered}
        self.assertEqual(recovery.historical(donor,query,"resident"),proof)
        with self.assertRaises(ValueError):
            recovery.historical(donor,{**query,"offer":replacement},"resident")
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener=link.Listener(donor,"127.0.0.1",0)
            worker=threading.Thread(target=listener.serve,daemon=True);worker.start()
            try: self.assertEqual(receiver.confirm_cancelled("127.0.0.1",listener.port),proof)
            finally: listener.close();worker.join(7)
        self.assertEqual(self.read(self.src),self.before[0])
        self.assertEqual(self.read(self.dst),self.before[1])


    def test_refused_historical_return_retries_against_original_departure(self):
        out=self.export(self.offer());self.arrival(out)
        target=self.read(self.src)
        original=v2.return_offer(self.src,self.ak,self.b,UID,"5"*64,REPO,confirmation=self.confirm,now=1004)
        back=v2.export(self.dst,self.bk,self.pins,original,target,REPO,confirmation=self.confirm,now=1004)
        refusal=v2.refuse_resident(self.src,self.ak,self.pins,back,confirmation=self.confirm,now=1005)
        v2.refund_resident(self.dst,self.bk,self.pins,back,refusal,REPO,confirmation=self.confirm,now=1006)
        self.save(self.dst,lambda d:d["world"]["creatures"][0].update(pos={"$vec2":[1250,220]}),1007)
        store=WorldStore(self.dst,readonly=True)
        try: hints=v2.retry_candidates(store,v2.guard(self.dst,store.db),self.a)
        finally: store.close()
        self.assertEqual(hints[UID]["returnOf"],original["body"]["returnOf"])
        snap={**self.read(self.dst),"retryCandidates":hints}
        bundle=v2.select_offer(self.src,self.ak,self.b,snap,"6"*64,REPO,confirmation=self.confirm,
                               now=1008,entry_side="left",allow_forwards=True)
        self.assertIsNotNone(bundle)
        offered=bundle["offer"];self.assertTrue(cap.is_return(offered["body"]))
        self.assertEqual(cap.generation(offered["body"]),3)
        from services import shared_v2_frame as frame
        store=WorldStore(self.dst,readonly=True)
        try:
            store.db.execute("BEGIN")
            _,event=frame.prepare(store,{"kind":"export","offer":offered,"targetSnapshot":bundle["targetSnapshot"]},
                                  self.bk,self.pins,REPO,snap["snapshotId"],1008)
        finally: store.close()
        capsule=v2.export(self.dst,self.bk,self.pins,offered,bundle["targetSnapshot"],REPO,
                          confirmation=self.confirm,now=1008)
        self.assertEqual(capsule,event["capsule"])
        receipt=v2.import_resident(self.src,self.ak,self.pins,capsule,REPO,confirmation=self.confirm,now=1009)
        self.assertEqual(v2.import_resident(self.src,self.ak,self.pins,capsule,REPO,confirmation=self.confirm,now=1010),receipt)
        with self.assertRaises(ValueError):
            v2.import_resident(self.src,self.ak,self.pins,back,REPO,confirmation=self.confirm,now=1010)
        self.assertEqual([c["uuid"] for c in self.read(self.src)["data"]["world"]["creatures"]],[UID])
        self.assertEqual(self.read(self.dst)["data"]["world"]["creatures"],[])
        self.assertEqual(plan.totals(self.read(self.src)["data"]),{"digest":2,"gut":3,"body":12.5})
        for path,role in ((self.src,"import"),(self.dst,"export")):
            store=WorldStore(path,readonly=True)
            try:
                self.assertTrue(v2.guard(path,store.db))
                self.assertEqual(v2.latest_roles(v2.events(store.db))[UID],(3,role))
            finally: store.close()


    def test_refunded_resident_can_divert_to_unvisited_third_owner(self):
        first=self.export(self.offer())
        refusal=v2.refuse_resident(self.dst,self.bk,self.pins,first,confirmation=self.confirm,now=1002)
        v2.refund_resident(self.src,self.ak,self.pins,first,refusal,REPO,confirmation=self.confirm,now=1003)
        self.save(self.src,lambda d:d["world"]["creatures"][0].update(pos={"$vec2":[1250,220]}),1004)
        ck,c,cp=keys.device(self.root/"c")
        third=self.root/"third"
        store=WorldStore(third)
        try: store.save(data(False),now=1004)
        finally: store.close()
        v2.enroll(third,ck,confirmation=self.confirm)
        store=WorldStore(self.src,readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.guard(self.src,store.db)
            hints=v2.forward_candidates(store,auth,c)
            self.assertEqual(hints[UID]["generation"],2)
            self.assertIs(hints[UID]["refunded"],True)
            self.assertEqual(hints[UID]["receiptDigest"],cap.hash_value(refusal))
            self.assertEqual(v2.forward_candidates(store,auth,self.b),{})
            self.assertEqual(v2.retry_candidates(store,auth,c),{})
        finally: store.close()
        snap={**self.read(self.src),"forwardCandidates":hints}
        selected=v2.select_offer(third,ck,self.a,snap,"7"*64,REPO,confirmation=self.confirm,
                                 now=1005,entry_side="left",allow_forwards=True)
        self.assertIsNotNone(selected)
        offered=selected["offer"];pins={self.a:self.pins[self.a],c:cp}
        bad=deepcopy(offered["body"]);bad["forwardOf"]["receiptDigest"]="0"*64
        before=self.read(self.src)
        with self.assertRaises(ValueError):
            v2.export(self.src,self.ak,pins,cap.signed("offer",bad,ck),selected["targetSnapshot"],REPO,
                      confirmation=self.confirm,now=1005)
        self.assertEqual(self.read(self.src),before)
        capsule=v2.export(self.src,self.ak,pins,offered,selected["targetSnapshot"],REPO,
                          confirmation=self.confirm,now=1005)
        receipt=v2.import_resident(third,ck,pins,capsule,REPO,confirmation=self.confirm,now=1006)
        self.assertEqual(v2.import_resident(third,ck,pins,capsule,REPO,confirmation=self.confirm,now=1007),receipt)
        self.assertEqual(plan.totals(self.read(third)["data"]),{"digest":2,"gut":3,"body":12.5})
        self.assertEqual(self.read(self.src)["data"]["world"]["creatures"],[])
        self.assertEqual(self.read(self.dst)["data"]["world"]["creatures"],[])
        with self.assertRaises(ValueError): self.arrival(first,1007)
        for path,generation,role in ((self.src,2,"export"),(self.dst,0,"refusal"),(third,2,"import")):
            store=WorldStore(path,readonly=True)
            try:
                self.assertTrue(v2.guard(path,store.db))
                self.assertEqual(v2.latest_roles(v2.events(store.db))[UID],(generation,role))
            finally: store.close()


    def test_lifecycle_receipt_current_and_archived_death_without_remote_mutation(self):
        import ipaddress
        import threading
        from services import shared_lifecycle_link as lifecycle, shared_v2_link as link, shared_tls as tls
        capsule=self.export(self.offer());receipt=self.arrival(capsule)
        def die(d):
            d["world"]["creatures"]=[]
            d["life"]["lineage"][UID].update(death_at=123,death_cause="predation",age_at_death=315576000)
            d["archiveCandidates"]=[UID]
        certs=[tls.certificate(self.root/x)[3].read_text() for x in ("a","b")]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        trust=tls.Trust([certs[1]])
        # Use the bootstrap listener to prove the query does not depend on
        # which invitation is currently active in the receiving region.
        endpoint=link.SnapshotEndpoint(self.dst,self.root/"b",tls.Trust([certs[0]]),net,lambda:True)
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            listener=link.Listener(endpoint,"127.0.0.1",0)
            worker=threading.Thread(target=listener.serve,daemon=True);worker.start()
            try:
                def fetch():
                    return lifecycle.fetch(self.src,self.root/"a",trust,net,"127.0.0.1",listener.port,self.id)
                alive=fetch()
                self.assertEqual(alive["body"]["state"],"alive")
                self.assertIsNone(alive["body"]["death"])
                self.save(self.dst,die,1004)
                dead=fetch()
                self.assertEqual(dead["body"]["state"],"dead")
                self.assertEqual(dead["body"]["death"]["cause"],"predation")
                self.assertEqual(dead["body"]["death"]["evidence"],"current")
                with self.assertRaises(ValueError):
                    lifecycle.verify(capsule,dead,self.pins,"0"*64)
                def prune(d):
                    d["archiveCandidates"]=[]
                    del d["life"]["lineage"][UID]
                self.save(self.dst,prune,1005)
                before=[self.read(x) for x in (self.src,self.dst)]
                archived=fetch()
                self.assertEqual(archived["body"]["state"],"dead")
                self.assertEqual(archived["body"]["death"]["evidence"],"archive")
                self.assertEqual(archived["body"]["death"]["lineageDigest"],dead["body"]["death"]["lineageDigest"])
                self.assertEqual(self.arrival(capsule,1006),receipt)
                self.assertEqual([self.read(x) for x in (self.src,self.dst)],before)
            finally: listener.close();worker.join(7)


    def test_owner_lifecycle_query_rechecks_policy_and_current_route(self):
        import ipaddress
        from services import shared_owner_lifecycle as owner, shared_leave_status as leave
        from services import shared_settlement as settlement
        from services import shared_lifecycle_link as lifecycle
        capsule=self.export(self.offer());receipt=self.arrival(capsule)
        scope=Worlds(self.src).context()
        self.assertNotIn("recentExports",leave.summarize(self.src,scope,self.pins))
        settlement.put_once(v2.directory(self.src),"v2-delivery-"+self.id+".json",receipt)
        summary=leave.summarize(self.src,scope,self.pins)
        self.assertEqual(summary["recentExports"],[{"id":self.id,"subject":UID,
            "species":capsule["body"]["creature"]["spec"]["id"],"generation":0,
            "sourceHead":capsule["body"]["sourceHead"]}])
        self.assertNotIn("recentExports",leave.summarize(self.src,scope,{}))
        cmd={"op":owner.OP,**scope,"id":self.id}
        with self.assertRaises(ValueError): owner.command(self.src,cmd,scope,None,{})
        with self.assertRaises(ValueError): owner.command(self.src,{**cmd,"address":"127.0.0.1"},scope,"owner",{})
        self.assertFalse(owner.command(self.src,cmd,scope,"owner",{})["available"])
        selected=(str(self.root/"a"),"pinned",ipaddress.IPv4Network("192.168.1.0/24"),"192.168.1.8",5001,0,cap.hash_value(capsule))
        proof={"body":{"subject":UID,"generation":0,"state":"dead",
                       "death":{"at":123,"age":456,"cause":"predation","evidence":"archive","lineageDigest":"f"*64}}}
        with patch.object(owner,"route",return_value=selected),patch.object(owner.tls,"Trust"),patch.object(lifecycle,"fetch",return_value=proof):
            result=owner.command(self.src,cmd,scope,"owner",{})
            self.assertTrue(result["available"])
            self.assertEqual(result["death"],{"at":123,"age":456,"cause":"predation"})
            self.assertFalse(result["ecologyWrites"])
        with patch.object(owner,"route",side_effect=[selected,ValueError("policy changed")]),patch.object(owner.tls,"Trust"),patch.object(lifecycle,"fetch",return_value=proof):
            self.assertEqual(owner.command(self.src,cmd,scope,"owner",{}),
                {"version":1,**scope,"id":self.id,"ecologyWrites":False,"available":False})


    def test_owner_history_cursor_and_combined_delivery_route(self):
        from services import shared_owner_lifecycle as owner, shared_leave_status as leave
        from services import shared_settlement as settlement, shared_tls as tls
        from services.shared_independent_release import atomic_private
        from services.shared_transaction import canonical
        capsule=self.export(self.offer());receipt=self.arrival(capsule)
        scope=Worlds(self.src).context()
        settlement.put_once(v2.directory(self.src),"v2-delivery-"+self.id+".json",receipt)
        page=leave.summarize(self.src,scope,self.pins,paged=True)
        self.assertEqual(len(page["departures"]),1)
        self.assertIsNone(page["next"])
        row=page["departures"][0]
        cursor={k:row[k] for k in ("sourceHead","id")}
        self.assertEqual(leave.summarize(self.src,scope,self.pins,paged=True,before=cursor)["departures"],[])
        self.assertEqual(leave.summarize(self.src,scope,{},paged=True)["departures"],[])
        pem=tls.certificate(self.root/"b")[3].read_text()
        fp=self.root/"frame.json";dp=self.root/"combined.json"
        rp=self.root/"resident.json";xp=self.root/"resource.json"
        atomic_private(fp,canonical({"version":2,"confirmation":self.confirm,"identityRoot":str(self.root/"a"),
                                    "worldRoot":str(self.src.resolve()),"peerCertificate":pem}))
        cfg={"version":2,"network":"192.168.1.0/24","address":"192.168.1.10","peerAddress":"192.168.1.11","port":5001,"peerPort":5001}
        atomic_private(rp,canonical({**cfg,"offer":capsule["body"]["offer"]}))
        atomic_private(xp,canonical({**cfg,"port":5002,"peerPort":5002,"resourceOffer":{}}))
        atomic_private(dp,canonical({"version":2,"residentConfig":str(rp),"resourceConfig":str(xp)}))
        env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_WORLD_MASTER":str(self.src),"NEONOCEAN_SHARED_POLICY":"test",
             "NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(fp),"NEONOCEAN_SHARED_V2_DELIVERY_CONFIG":str(dp)}
        with patch.object(owner.frame,"allowed_certificates",return_value={pem}):
            selected=owner.route(self.src,scope,self.id,env)
            self.assertEqual(selected[3:5],("192.168.1.11",5001))
        with patch.object(owner.frame,"allowed_certificates",return_value=set()):
            with self.assertRaises(ValueError): owner.route(self.src,scope,self.id,env)
        cmd={"op":owner.HISTORY_OP,**scope}
        with self.assertRaises(ValueError): owner.history(self.src,cmd,scope,None,env)
        with self.assertRaises(ValueError): owner.history(self.src,{**cmd,"before":{"id":self.id,"sourceHead":True}},scope,"owner",env)
        with patch.object(leave,"query",return_value=page):
            result=owner.history(self.src,cmd,scope,"owner",env)
            self.assertTrue(result["available"])
            self.assertEqual(result["departures"],[row])
        with patch.object(leave,"query",return_value={"available":False}):
            self.assertFalse(owner.history(self.src,cmd,scope,"owner",env)["available"])

    def test_leave_and_history_reject_revocation_during_verified_scan(self):
        from services import shared_leave_status as leave, shared_tls as tls
        from services import shared_settlement as settlement
        from services.shared_independent_release import atomic_private
        from services.shared_transaction import canonical
        capsule=self.export(self.offer());receipt=self.arrival(capsule)
        scope=Worlds(self.src).context()
        settlement.put_once(v2.directory(self.src),"v2-delivery-"+self.id+".json",receipt)
        pem=tls.certificate(self.root/"b")[3].read_text()
        fp=self.root/"frame-policy-fence.json";pp=self.root/"leave-policy-fence.json"
        atomic_private(fp,canonical({"version":2,"confirmation":self.confirm,"identityRoot":str(self.root/"a"),
                                    "worldRoot":str(self.src.resolve()),"peerCertificate":pem}))
        policy={"enabled":True,"address":"192.168.1.10","network":"192.168.1.0/24","port":5001,"certificates":[pem]}
        atomic_private(pp,canonical(policy))
        env={"NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(fp),"NEONOCEAN_SHARED_POLICY":str(pp)}
        original=leave.summarize
        for paged in (False,True):
            atomic_private(pp,canonical(policy))
            stable=leave.query(self.src,scope,env,paged=paged)
            self.assertTrue(stable["available"])
            self.assertEqual(len(stable["departures" if paged else "recentExports"]),1)
            def revoke(*args,**kwargs):
                result=original(*args,**kwargs)
                atomic_private(pp,canonical({**policy,"enabled":False,"certificates":[]}))
                return result
            with patch.object(leave,"summarize",side_effect=revoke):
                self.assertEqual(leave.query(self.src,scope,env,paged=paged),{"available":False})
            disabled=leave.query(self.src,scope,env,paged=True)
            self.assertTrue(disabled["available"])
            self.assertEqual(disabled["departures"],[])
        # A managed release must not implicitly trust configured certificates
        # if its separate local authorization policy is absent.
        managed=leave.query(self.src,scope,{"NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(fp),
                                           "NEONOCEAN_RELEASE_ROOT":str(self.root)},paged=True)
        self.assertTrue(managed["available"])
        self.assertEqual(managed["departures"],[])



    def test_shared_activity_retains_departure_arrival_and_delivery_ids(self):
        from services import shared_activity, shared_settlement as settlement
        capsule=self.export(self.offer())
        receipt=self.arrival(capsule)
        source=Worlds(self.src).context();target=Worlds(self.dst).context()
        pending=shared_activity.page(self.src,source,{self.b:self.pins[self.b]})
        self.assertEqual([row["kind"] for row in pending["events"]],["resident_export"])
        settlement.put_once(v2.directory(self.src),"v2-delivery-"+self.id+".json",receipt)
        delivered=shared_activity.page(self.src,source,{self.b:self.pins[self.b]})
        self.assertEqual({row["kind"] for row in delivered["events"]},{"resident_export","resident_delivery"})
        self.assertIn(pending["events"][0],delivered["events"])
        self.assertEqual(delivered,shared_activity.page(self.src,source,{self.b:self.pins[self.b]}))
        received=shared_activity.page(self.dst,target,{self.a:self.pins[self.a]})
        self.assertEqual([row["kind"] for row in received["events"]],["resident_import"])
        self.assertEqual(received["events"][0]["resident"]["subject"],UID)
        self.assertEqual(shared_activity.page(self.src,source,{})["events"],[])
        first=delivered["events"][0]
        tail=shared_activity.page(self.src,source,{self.b:self.pins[self.b]},
                                  {k:first[k] for k in ("issuedAt","id")})
        self.assertEqual(tail["events"],delivered["events"][1:])


    def test_shared_encounter_projection_requires_import_and_latest_arrival(self):
        from services import shared_activity
        self.arrival(self.export(self.offer()))
        for root,expected in ((self.src,False),(self.dst,True)):
            store=WorldStore(root,readonly=True)
            try:
                row=shared_activity.encounter_import(store.db,self.id)
                self.assertEqual(row is not None,expected)
                self.assertIsNone(shared_activity.encounter_import(store.db,"0"*64))
                if expected:
                    self.assertEqual(row["kind"],"import")
                    sid=store.load()["snapshotId"]
                    self.assertFalse(shared_activity.encounter_after_arrival(store.db,UID,sid,row))
                    self.assertTrue(shared_activity.encounter_after_arrival(store.db,UID,sid+1,row))
                    arrival=row
            finally: store.close()
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE observe_migration_history(snapshot_id INTEGER,uid TEXT,direction TEXT,reason TEXT)")
        db.executemany("INSERT INTO observe_migration_history VALUES(?,?,?,?)",[
            (2,UID,"arrival","shared_v2"),(4,UID,"departure","shared_v2"),
            (6,UID,"arrival","manual"),(8,UID,"arrival","shared_v2")])
        self.assertFalse(shared_activity.encounter_after_arrival(db,UID,3,arrival))
        db.execute("CREATE TABLE shared_v2_movement_binding(request TEXT PRIMARY KEY,snapshot_id INTEGER,subject TEXT,kind TEXT,event_digest TEXT)")
        db.execute("INSERT INTO shared_v2_movement_binding VALUES(?,?,?,?,?)",
                   (self.id,2,UID,"import",v2.sha(v2.tx.canonical(arrival))))
        for sid,expected in ((1,False),(2,False),(3,True),(4,False),(5,False),
                             (6,False),(7,False),(8,False),(9,False)):
            self.assertEqual(shared_activity.encounter_after_arrival(db,UID,sid,arrival),expected)
        db.execute("UPDATE shared_v2_movement_binding SET event_digest=?",("0"*64,))
        with self.assertRaisesRegex(ValueError,"movement binding"):
            shared_activity.encounter_after_arrival(db,UID,3,arrival)


    def test_resident_clock_rebase_preserves_remaining_native_cooldowns(self):
        from services.shared_resident_clock import rebase
        resident={"age_seconds":500,"cooldown_until":1020,"last_life_event":970,
                  "reproductive_ready_at":0,"next_excretion":2015,
                  "combat_recover_until":2010,"combat_strike_until":1990,
                  "combat_retreat_pos":{"$vec2":[1200,50]},"last_action":2995}
        rebase(resident,{"life":1000,"ecology":2000,"world":3000},
               {"life":10,"ecology":20,"world":30})
        self.assertEqual(resident,{"age_seconds":500,"cooldown_until":30,"last_life_event":-20,
                                   "reproductive_ready_at":0,"next_excretion":35,
                                   "combat_recover_until":30,"combat_strike_until":20,"last_action":25})

    def test_migration_storage_rejects_clock_and_unrelated_lineage_changes(self):
        offered=self.offer()
        reader=WorldStore(self.src,readonly=True)
        try: scope=v2.guard(self.src,reader.db)["scope"]
        finally: reader.close()
        candidate,capsule=cap.debit(self.before[0],self.before[1],offered,self.ak,self.pins,scope,REPO,1001)
        event={"id":self.id,"kind":"export","subject":UID,"capsule":capsule,"receipt":None}
        changed=deepcopy(candidate);changed["world"]["elapsed"]+=1
        with self.assertRaisesRegex(ValueError,"simulation clock changed"):
            v2.require_migration_isolation(self.before[0]["data"],changed,event)
        changed=deepcopy(candidate);changed["life"]["lineage"]["unrelated"]={}
        with self.assertRaisesRegex(ValueError,"unrelated lineage changed"):
            v2.require_migration_isolation(self.before[0]["data"],changed,event)


    def test_shared_rendezvous_is_local_and_signed_handoff_bound(self):
        from services.shared_resident_clock import rebase
        row={"sharedRendezvous":{"version":1,"kind":"pursuit","target":UID,"request":self.id,"until":130}}
        rebase(row,{"life":100,"ecology":100,"world":120},{"life":200,"ecology":200,"world":220})
        self.assertNotIn("sharedRendezvous",row)
        offered=self.offer();capsule=self.export(offered)
        self.arrival(capsule)
        arrived=self.read(self.dst)["data"]
        self.assertNotIn("sharedRendezvous",arrived["world"]["creatures"][0])
        forged=deepcopy(arrived)
        forged["world"]["creatures"][0]["sharedRendezvous"]={"version":1,"kind":"pursuit","target":UID,"request":self.id,"until":130}
        evt={"kind":"import","subject":UID,"capsule":capsule}
        with self.assertRaisesRegex(ValueError,"rendezvous binding"):
            v2.require_migration_isolation(self.before[1]["data"],forged,evt)


    def test_large_historical_offer_cache_is_bounded_and_immutable(self):
        from services import shared_settlement as settlement
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            value={"witness":"a"*16384}
            with self.assertRaises(ValueError): settlement.put_once(root,"offer.json",value)
            settlement.put_once(root,"offer.json",value,limit=cap.LIMIT)
            self.assertEqual(settlement.private_read(root/"offer.json",limit=cap.LIMIT),value)
            with self.assertRaises(ValueError): settlement.private_read(root/"offer.json")
            with self.assertRaises(ValueError): settlement.put_once(root,"offer.json",{"witness":"different"},limit=cap.LIMIT)
