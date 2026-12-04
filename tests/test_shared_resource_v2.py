"""Resource V2 protocol and WorldStore atomic journal integration."""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from services import shared_identity as keys, shared_v2_store as v2
from services import shared_resource_v2 as resource, shared_resource_journal as journal
from services import shared_stock_plan as stock
from services.world_store import WorldStore
from services.shared_ledger_gate import require_inventory
from services.worlds import Worlds
from test_shared_transfer_lab import data, REPO


class SharedResourceV2Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.src=self.root/"source";self.dst=self.root/"target"
        self.ak,self.a,ap=keys.device(self.root/"a")
        self.bk,self.b,bp=keys.device(self.root/"b")
        self.pins={self.a:ap,self.b:bp}
        self.scopes={}
        for root,key,mass in ((self.src,self.ak,100),(self.dst,self.bk,20)):
            d=data(False);b=d["balance"]
            for k in stock.RESOURCE: b["resourceLedger"].setdefault(k,0)
            for k in stock.MATERIAL: b["materialLedger"].setdefault(k,0)
            b["stocks"]["krill"]=mass
            b["resourceLedger"]["stockOpening"]+=mass
            b["materialLedger"]["totalOpening"]+=mass
            b["sixPoolGate"]["opening"]+=mass
            b["sixPoolGate"]["current"]+=mass
            b.update(stockImported=0,importWindow=int(d["ecology"]["clock"]/3600),importUsed=0)
            store=WorldStore(root)
            try: store.save(d,now=1000)
            finally: store.close()
            self.scopes[root]=v2.enroll(root,key,confirmation=v2.CONFIRM)["scope"]
        self.activation=v2.target_activation(self.dst)
        self.id="a"*64

    def read(self,root):
        store=WorldStore(root,readonly=True)
        try: return store.load()
        finally: store.close()

    def offered(self):
        return resource.offer(self.read(self.dst),REPO,self.bk,self.pins,source=self.a,
            source_scope=self.scopes[self.src],target_scope=self.scopes[self.dst],activation=self.activation,
            id=self.id,kind="stock",rows=[{"id":"b"*64,"stock":"krill","amount":15}],
            source_index=0,now=1001)

    def apply(self,root,key,request,stamp):
        store=WorldStore(root)
        try:
            before=store.load()
            auth=v2.guard(root,store.db)
            after,event=journal.prepare(store,request,key,self.pins,REPO,auth,stamp,v2.target_activation(root))
            if after is not None:
                store.save(after,now=stamp,expected_head=before["snapshotId"],_v2_event=event)
            return event
        finally: store.close()

    def test_stock_debit_credit_settle_and_duplicate_retry(self):
        offered=self.offered()
        initial=[self.read(root) for root in (self.src,self.dst)]
        request={"kind":"resource_debit","offer":offered}
        debit=self.apply(self.src,self.ak,request,1001)
        self.assertEqual(self.apply(self.src,self.ak,request,1002),debit)
        self.assertEqual(self.read(self.src)["data"]["balance"]["stocks"]["krill"],85)
        self.assertEqual(self.read(self.dst),initial[1])
        request={"kind":"resource_credit","debit":debit["debit"]}
        credited=self.apply(self.dst,self.bk,request,1002)
        self.assertEqual(self.apply(self.dst,self.bk,request,1003),credited)
        self.assertEqual(self.read(self.dst)["data"]["balance"]["stocks"]["krill"],35)
        request={"kind":"resource_settle","debit":debit["debit"],"receipt":credited["receipt"]}
        settled=self.apply(self.src,self.ak,request,1003)
        self.assertEqual(self.apply(self.src,self.ak,request,1004),settled)
        after=[self.read(root) for root in (self.src,self.dst)]
        self.assertAlmostEqual(sum(s["data"]["balance"]["sixPoolGate"]["current"] for s in initial),
                               sum(s["data"]["balance"]["sixPoolGate"]["current"] for s in after))
        for root in (self.src,self.dst):
            store=WorldStore(root,readonly=True)
            try:
                require_inventory(store.load()["data"])
                self.assertTrue(v2.guard(root,store.db))
                self.assertEqual(v2.latest_roles(v2.events(store.db)),{})
            finally: store.close()

    def test_independent_resource_receipt_queues_terminal_only_frame(self):
        import ipaddress
        import os
        import threading
        from services import shared_escrow_recovery as recovery, shared_peer as peer
        from services import shared_tls as tls, shared_runtime, shared_v2_frame as frame
        from services.shared_independent_release import atomic_private
        from services.shared_transaction import canonical
        offered=self.offered()
        debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},1001)["debit"]
        source=self.read(self.src)
        scope=Worlds(self.src).context();target_scope=Worlds(self.dst).context()
        net=ipaddress.IPv4Network("192.168.1.0/24")
        _,desc=shared_runtime.project(self.read(self.dst),REPO,1001)
        pem=tls.certificate(self.root/"b")[3].read_text()
        trust=tls.Trust([pem])
        target_trust=tls.Trust([tls.certificate(self.root/"a")[3].read_text()])
        runtime=self.root/"runtime";runtime.mkdir(mode=0o700)
        config=self.root/"frame.json";policy=self.root/"policy.json"
        atomic_private(config,canonical({"version":2,"confirmation":v2.CONFIRM,
            "identityRoot":str(self.root/"a"),"worldRoot":str(self.src),"peerCertificate":pem}))
        atomic_private(policy,canonical({"enabled":True,"address":"192.168.1.10",
            "network":str(net),"port":5000,"certificates":[pem]}))
        env={"NEONOCEAN_SHARED_V2_FRAME":"1","NEONOCEAN_SHARED_RESOURCE_FRAME":"1",
             "NEONOCEAN_SHARED_TERMINAL_ONLY":"1","NEONOCEAN_RUNTIME_DIR":str(runtime),
             "NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(config),"NEONOCEAN_SHARED_POLICY":str(policy),
             "NEONOCEAN_WORLD_MASTER":str(self.src)}
        with patch.object(peer,"private_endpoint",side_effect=lambda address,network:address):
            server=peer.Server(self.root/"b",target_trust,"127.0.0.1",net,desc,
                ordered=True,receipt_scope=(self.dst,target_scope))
            worker=threading.Thread(target=server.serve,daemon=True);worker.start()
            try:
                def recover():
                    return recovery.recover_receipt(self.src,scope,self.root/"a",trust,net,
                        "127.0.0.1",server.port,policy,lambda:True,kind="resource",
                        runtime=runtime,frame_config=config)
                self.assertFalse(recover())
                credit=self.apply(self.dst,self.bk,{"kind":"resource_credit","debit":debit},1002)
                self.assertTrue(recover())
                request={"kind":"resource_settle","debit":debit,"receipt":credit["receipt"]}
                self.assertEqual(frame.read_private(runtime/"v2-frame-request.json",frame.REQUEST_LIMIT),request)
                self.assertFalse(recover())
                self.assertEqual(self.read(self.src),source)
                base=source["snapshotId"]
                with patch.dict(os.environ,env,clear=True):
                    store=WorldStore(self.src,readonly=True)
                    try:
                        with self.assertRaisesRegex(ValueError,"terminal-only"):
                            frame.prepare(store,{"kind":"resource_debit","offer":offered},self.ak,self.pins,REPO,base,1003)
                    finally: store.close()
                    frame.plan(self.src,runtime,config,base,REPO)
                    frame.commit(self.src,runtime,config,base,REPO)
                self.assertEqual(self.read(self.src)["data"],source["data"])
                self.assertIsNone(recovery.pending(self.src,self.ak,self.pins,self.b,"resource"))
                self.assertFalse(recover())
            finally:
                server.close();worker.join(7)

    def test_independent_resource_refusal_requires_exact_signed_debit(self):
        from services import shared_escrow_recovery as recovery, shared_v2_frame as frame, shared_tls as tls
        from services.shared_independent_release import atomic_private
        from services.shared_transaction import canonical
        offered=self.offered()
        debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},1001)["debit"]
        now=offered["body"]["expiresAt"]+resource.REFUSAL_GRACE
        for root in (self.src,self.dst):
            store=WorldStore(root)
            try:
                old=store.load();store.save(old["data"],now=now,expected_head=old["snapshotId"])
            finally: store.close()
        refused=self.apply(self.dst,self.bk,{"kind":"resource_refuse","debit":debit},now)["receipt"]
        pem=tls.certificate(self.root/"b")[3].read_text()
        runtime=self.root/"runtime";runtime.mkdir(mode=0o700)
        config=self.root/"frame.json";policy=self.root/"policy.json"
        atomic_private(config,canonical({"version":2,"confirmation":v2.CONFIRM,
            "identityRoot":str(self.root/"a"),"worldRoot":str(self.src),"peerCertificate":pem}))
        atomic_private(policy,canonical({"enabled":True,"address":"192.168.1.10",
            "network":"192.168.1.0/24","port":5000,"certificates":[pem]}))
        scope=Worlds(self.src).context()
        def queue(receipt,guard=lambda:True):
            return recovery.queue_resource_terminal(self.src,scope,self.ak,self.pins,debit,
                receipt,policy,guard,runtime,config)
        forged=deepcopy(refused);forged["proof"]="0"*128
        with self.assertRaises(ValueError): queue(forged)
        self.assertFalse(queue(refused,lambda:False))
        self.assertFalse((runtime/"v2-frame-request.json").exists())
        self.assertTrue(queue(refused))
        request=frame.read_private(runtime/"v2-frame-request.json",frame.REQUEST_LIMIT)
        self.assertEqual(request,{"kind":"resource_refund","debit":debit,"refusal":refused})
        self.apply(self.src,self.ak,request,now)
        self.assertEqual(self.read(self.src)["data"]["balance"]["stocks"]["krill"],100)
        self.assertIsNone(recovery.pending(self.src,self.ak,self.pins,self.b,"resource"))

    def test_signature_tampering_and_admission_binding(self):
        offered=self.offered()
        proof=resource.admission(offered,self.bk,self.pins,self.activation,"c"*64,now=1001)
        resource.verify_admission(proof,offered,self.pins,"c"*64)
        with self.assertRaises(ValueError): resource.verify_admission(proof,offered,self.pins,"d"*64)
        bad=deepcopy(offered);bad["body"]["rows"][0]["amount"]=16
        with self.assertRaises(ValueError): resource.read_offer(bad,self.pins)
        after,debited=resource.debit(self.read(self.src),REPO,self.ak,self.pins,offered,self.scopes[self.src],now=1001)
        with self.assertRaises(ValueError):
            resource.credit(self.read(self.dst),REPO,self.bk,self.pins,debited,self.scopes[self.dst],
                activation={**self.activation,"worldId":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"},now=1002)

    def test_interrupted_checkpoint_replays_only_exact_resource_debit(self):
        offered=self.offered();before=self.read(self.src)
        request={"kind":"resource_debit","offer":offered}
        real=v2.advance
        def interrupted(*args):
            real(*args)
            raise OSError("injected after external checkpoint")
        with patch.object(v2,"advance",side_effect=interrupted):
            with self.assertRaises(OSError): self.apply(self.src,self.ak,request,1001)
        self.assertEqual(self.read(self.src),before)
        recovered=v2.recover_pending(self.src)
        self.assertGreater(recovered,before["snapshotId"])
        event=self.apply(self.src,self.ak,request,1002)
        self.assertEqual(event["kind"],"resource_debit")
        self.assertEqual(self.read(self.src)["data"]["balance"]["stocks"]["krill"],85)
        self.assertIsNone(v2.recover_pending(self.src))


    def test_tls_delivery_uses_committed_proofs_and_local_mailbox(self):
        import ipaddress
        import os
        import threading
        import time
        from services import shared_resource_link as link, shared_tls as tls
        from services import shared_v2_frame as frame, shared_transaction as tx
        from services.shared_terminal_link import Listener
        from services.shared_independent_release import atomic_private
        stamp=time.time()
        for root in (self.src,self.dst):
            store=WorldStore(root)
            try:
                old=store.load();store.save(old["data"],now=stamp,expected_head=old["snapshotId"])
            finally: store.close()
        offered=resource.offer(self.read(self.dst),REPO,self.bk,self.pins,source=self.a,
            source_scope=self.scopes[self.src],target_scope=self.scopes[self.dst],activation=self.activation,
            id=self.id,kind="stock",rows=[{"id":"b"*64,"stock":"krill","amount":15}],
            source_index=0,now=stamp)
        endpoints=[];runtimes=[];configs=[]
        for root,identity,remote in ((self.src,"a","b"),(self.dst,"b","a")):
            cert=tls.certificate(self.root/remote)[3].read_text()
            endpoint=link.Endpoint(root,self.root/identity,tls.Trust([cert]),offered,
                ipaddress.IPv4Network("192.168.1.0/24"),REPO,confirmation=v2.CONFIRM,policy_guard=lambda:True)
            endpoints.append(endpoint)
            runtime=self.root/(identity+"-runtime");runtime.mkdir(mode=0o700);runtimes.append(runtime)
            config=self.root/(identity+"-frame.json");configs.append(config)
            atomic_private(config,tx.canonical({"version":2,"confirmation":v2.CONFIRM,
                "identityRoot":str(self.root/identity),"peerCertificate":cert,"worldRoot":str(root)}))
        a,b=endpoints
        listeners=[];threads=[]
        def apply_frame(i):
            root=(self.src,self.dst)[i]
            runtime=runtimes[i];config=configs[i]
            env={"NEONOCEAN_SHARED_V2_FRAME":"1","NEONOCEAN_SHARED_RESOURCE_FRAME":"1",
                 "NEONOCEAN_RUNTIME_DIR":str(runtime),"NEONOCEAN_SHARED_V2_FRAME_CONFIG":str(config)}
            with patch.dict(os.environ,env,clear=True):
                base=self.read(root)["snapshotId"]
                frame.plan(root,runtime,config,base,REPO)
                receipt=frame.commit(root,runtime,config,base,REPO)
                self.assertTrue(receipt["ok"])
            (runtime/"v2-frame-request.json").unlink()
        try:
            with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
                for endpoint in endpoints:
                    listener=Listener(endpoint,"127.0.0.1",0);listeners.append(listener)
                    thread=threading.Thread(target=listener.serve,daemon=True);threads.append(thread);thread.start()
                source,target=listeners
                from deployment.shared_v2_delivery import resolve_resource_offer
                cache=self.root/"resource-cache"/"offer.json"
                config={"resourceDiscoverPath":str(cache),"peerAddress":"127.0.0.1","peerPort":target.port}
                fc={"identityRoot":str(self.root/"a"),"peerCertificate":tls.certificate(self.root/"b")[3].read_text()}
                self.assertEqual(resolve_resource_offer(config,a.network,fc,lambda:True),offered)
                with patch.object(link,"discover",side_effect=AssertionError("retained offer must be reused")):
                    self.assertEqual(resolve_resource_offer(config,a.network,fc,lambda:True),offered)
                before=self.read(self.src)
                self.assertTrue(link.tick(a,"127.0.0.1",target.port,runtimes[0]))
                self.assertEqual(self.read(self.src),before)
                self.assertIsNone(b.fetch("127.0.0.1",source.port))
                apply_frame(0)
                self.assertEqual(a.state()["phase"],"in_transit")
                self.assertTrue(link.tick(b,"127.0.0.1",source.port,runtimes[1]))
                self.assertFalse(link.tick(b,"127.0.0.1",source.port,runtimes[1]))
                self.assertIsNone(a.fetch("127.0.0.1",target.port))
                apply_frame(1)
                self.assertEqual(b.state()["phase"],"credited")
                self.assertTrue(link.tick(a,"127.0.0.1",target.port,runtimes[0]))
                apply_frame(0)
                self.assertEqual(a.state()["phase"],"settled")
                self.assertFalse(link.tick(a,"127.0.0.1",target.port,runtimes[0]))
                self.assertEqual(self.read(self.src)["data"]["balance"]["stocks"]["krill"],85)
                self.assertEqual(self.read(self.dst)["data"]["balance"]["stocks"]["krill"],35)
        finally:
            for listener in listeners: listener.close()
            for thread in threads: thread.join(7)


    def test_automatic_stock_policy_rechecks_donor_reserve(self):
        from services import shared_resource_auto as auto
        target=self.read(self.dst)
        rows=auto.choose(target["data"],{"phyto":0,"zoo":0,"krill":100},self.id)
        self.assertEqual(rows,[{"id":self.id,"stock":"krill","amount":4.0}])
        self.assertIsNone(auto.choose(target["data"],{"phyto":0,"zoo":0,"krill":50},self.id))
        offered=resource.offer(target,REPO,self.bk,self.pins,source=self.a,
            source_scope=self.scopes[self.src],target_scope=self.scopes[self.dst],activation=self.activation,
            id=self.id,kind="stock",rows=rows,source_index=0,now=1001,auto_stock=True)
        self.assertTrue(resource.read_offer(offered,self.pins)["autoStock"])
        donor=deepcopy(self.read(self.src)["data"])
        donor["balance"]["stocks"]["krill"]=52
        with self.assertRaisesRegex(ValueError,"donor reserve"):
            resource.check_auto_policy(donor,offered["body"],"debit")
        after,proof=resource.debit(self.read(self.src),REPO,self.ak,self.pins,offered,self.scopes[self.src],now=1001)
        self.assertEqual(after["balance"]["stocks"]["krill"],96)
        # Credit of already committed mass does not require the target
        # to remain below its original demand threshold.
        updated=deepcopy(target["data"])
        updated["balance"]["stocks"]["krill"]=25
        with self.assertRaisesRegex(ValueError,"target demand"):
            resource.check_auto_policy(updated,offered["body"],"admission")

    def test_resource_debit_reserves_terminal_journal_slot(self):
        offered=self.offered()
        with patch.object(v2,"MAX_RESOURCE_EVENTS",1):
            before=self.read(self.src)
            with self.assertRaisesRegex(ValueError,"reserved"):
                self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},1001)
            self.assertEqual(self.read(self.src),before)
        with patch.object(v2,"MAX_RESOURCE_EVENTS",2):
            debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},1001)
            credit=self.apply(self.dst,self.bk,{"kind":"resource_credit","debit":debit["debit"]},1002)
            settled=self.apply(self.src,self.ak,{"kind":"resource_settle","debit":debit["debit"],"receipt":credit["receipt"]},1003)
            self.assertEqual(settled["kind"],"resource_settle")
            self.assertEqual(self.read(self.src)["data"]["balance"]["stocks"]["krill"],85)


    def test_resource_cycle_archives_only_after_settlement(self):
        from types import SimpleNamespace
        from deployment import shared_v2_delivery as delivery
        from services import shared_v2_capsule as cap
        offered=self.offered()
        next_offer=resource.offer(self.read(self.dst),REPO,self.bk,self.pins,source=self.a,
            source_scope=self.scopes[self.src],target_scope=self.scopes[self.dst],activation=self.activation,
            id="d"*64,kind="stock",rows=[{"id":"e"*64,"stock":"krill","amount":4}],
            source_index=0,now=1001,auto_stock=True)
        src=self.root/"cycle-source"/"offer.json"
        dst=self.root/"cycle-target"/"offer.json"
        runtime=self.root/"cycle-runtime";runtime.mkdir()
        self.assertEqual(delivery.cache_resource_offer(src,offered),offered)
        self.assertEqual(delivery.cache_resource_offer(dst,offered),offered)
        debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},1001)
        credit=self.apply(self.dst,self.bk,{"kind":"resource_credit","debit":debit["debit"]},1002)
        pending={"phase":"in_transit","debit":debit["debit"],"receipt":None}
        source=SimpleNamespace(role="source",id=self.id,offered=offered,offer=offered["body"],
            pins=self.pins,state=lambda:pending,policy_guard=lambda:True)
        cfg={"resourceDiscoverPath":str(src),"resourceCycle":True,"peerAddress":"127.0.0.1","peerPort":1234}
        self.assertFalse(delivery.advance_resource_cycle(source,cfg,None,{},runtime))
        self.assertTrue(src.exists())
        settled=self.apply(self.src,self.ak,{"kind":"resource_settle","debit":debit["debit"],"receipt":credit["receipt"]},1003)
        pending.update(phase="settled",receipt=settled["receipt"])
        proof=cap.signed("resource-v2-settled",{"version":2,"id":self.id,"offerDigest":cap.hash_value(offered),
            "receiptDigest":cap.hash_value(credit["receipt"])},self.ak)
        target=SimpleNamespace(role="target",offered=offered,policy_guard=lambda:True,
            state=lambda:{"phase":"credited"},confirm_settled=lambda *_:proof)
        self.assertTrue(delivery.advance_resource_cycle(target,{"resourceAutoTargetPath":str(dst),
            "peerAddress":"127.0.0.1","peerPort":1234},None,{},runtime))
        self.assertFalse(dst.exists())
        self.assertTrue((dst.parent/(dst.name+".history")/(self.id+".json")).exists())
        from services import shared_resource_link as link, shared_tls as tls
        fc={"identityRoot":str(self.root/"a"),"peerCertificate":tls.certificate(self.root/"b")[3].read_text()}
        with patch.object(link,"discover",return_value=next_offer):
            self.assertTrue(delivery.advance_resource_cycle(source,cfg,None,fc,runtime))
        self.assertEqual(delivery.cache_resource_offer(src,offered),next_offer)
        self.assertTrue((src.parent/(src.name+".history")/(self.id+".json")).exists())


    def test_expired_resource_cancel_blocks_later_debit_and_preserves_mass(self):
        offered=self.offered()
        before=self.read(self.src)
        request={"kind":"resource_cancel","offer":offered}
        with self.assertRaises(ValueError): self.apply(self.src,self.ak,request,1001)
        self.assertEqual(self.read(self.src),before)
        now=offered["body"]["expiresAt"]
        cancelled=self.apply(self.src,self.ak,request,now)
        self.assertEqual(self.apply(self.src,self.ak,request,now+1),cancelled)
        resource.read_cancel(offered,cancelled["receipt"],self.pins)
        self.assertEqual(self.read(self.src)["data"],before["data"])
        # Even a clock rewind cannot turn a retained cancellation into debit.
        store=WorldStore(self.src)
        try:
            current=store.load()
            _,proof=resource.debit(before,REPO,self.ak,self.pins,offered,self.scopes[self.src],now=1001)
            event=journal.make("resource_debit",proof,self.pins)
            with self.assertRaisesRegex(ValueError,"conflict"):
                v2.validate_save(store.db,current["data"],event)
        finally: store.close()

    def test_stock_refusal_refund_is_exclusive_and_idempotent(self):
        offered=self.offered()
        initial=[self.read(root) for root in (self.src,self.dst)]
        debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},1001)
        request={"kind":"resource_refuse","debit":debit["debit"]}
        with self.assertRaises(ValueError): self.apply(self.dst,self.bk,request,1002)
        now=offered["body"]["expiresAt"]+resource.REFUSAL_GRACE
        # Keep both committed heads fresh, just as the running engines do.
        for root in (self.src,self.dst):
            store=WorldStore(root)
            try:
                old=store.load();store.save(old["data"],now=now,expected_head=old["snapshotId"])
            finally: store.close()
        refused=self.apply(self.dst,self.bk,request,now)
        self.assertEqual(self.apply(self.dst,self.bk,request,now+1),refused)
        self.assertEqual(self.read(self.dst)["data"],initial[1]["data"])
        with self.assertRaisesRegex(ValueError,"conflict"):
            self.apply(self.dst,self.bk,{"kind":"resource_credit","debit":debit["debit"]},now)
        refund_request={"kind":"resource_refund","debit":debit["debit"],"refusal":refused["receipt"]}
        # Donor may have exhausted its import budget while a debit was in
        # transit. A genuine signed refusal returns the same exported mass,
        # never grants permission to import new stock.
        store=WorldStore(self.src)
        try:
            snap=store.load();d=deepcopy(snap["data"])
            d["balance"]["importUsed"]=stock.IMPORT_LIMIT
            d["balance"]["stockImported"]=stock.IMPORT_LIMIT
            store.save(d,now=now,expected_head=snap["snapshotId"])
        finally: store.close()
        before=self.read(self.src)["data"]
        with self.assertRaisesRegex(ValueError,"credit capacity"):
            stock.local_candidate(before,offered["body"]["rows"],direction="credit")
        returned=self.apply(self.src,self.ak,refund_request,now)
        self.assertEqual(self.apply(self.src,self.ak,refund_request,now+1),returned)
        resource.read_refund(debit["debit"],returned["receipt"],self.pins)
        after=self.read(self.src)["data"]
        self.assertEqual(after["balance"]["importUsed"],before["balance"]["importUsed"])
        self.assertEqual(after["balance"]["importWindow"],before["balance"]["importWindow"])
        self.assertEqual(after["balance"]["stockImported"],before["balance"]["stockImported"])
        self.assertAlmostEqual(after["balance"]["materialLedger"]["externalInput"]-before["balance"]["materialLedger"]["externalInput"],15)
        self.assertAlmostEqual(after["balance"]["sixPoolGate"]["current"]-before["balance"]["sixPoolGate"]["current"],15)
        self.assertEqual(after["balance"]["stocks"]["krill"],100)
        self.assertEqual(self.read(self.dst)["data"]["balance"]["stocks"]["krill"],20)
        for root in (self.src,self.dst): require_inventory(self.read(root)["data"])


    def test_resource_history_outlives_resident_budget_and_keeps_checkpoint_binding(self):
        from services import shared_v2_capsule as cap, shared_transaction as tx
        offered=self.offered()
        now=offered["body"]["expiresAt"]
        before=self.read(self.src)
        # A reduced resident limit exercises the same separate counters
        # without requiring hundreds of full native snapshot fixtures.
        with patch.object(v2,"MAX_EVENTS",1),patch.object(v2,"MAX_RESOURCE_EVENTS",4):
            for i in range(4):
                body={**offered["body"],"id":format(i+100,"064x")}
                invitation=cap.signed(resource.DOMAIN+"offer",body,self.bk)
                event=self.apply(self.src,self.ak,{"kind":"resource_cancel","offer":invitation},now)
                self.assertEqual(event["kind"],"resource_cancel")
            store=WorldStore(self.src)
            try:
                log=v2.events(store.db)
                self.assertEqual(v2.events(store.db,verify_resources=False),log)
                self.assertEqual(v2.resource_capacity(log),(4,0))
                self.assertEqual(v2.latest_resident_events(log),[])
                self.assertTrue(v2.guard(self.src,store.db))
                self.assertEqual(store.load()["data"],before["data"])
                # Updating both the row and its local digest must not be
                # enough to forge the externally retained checkpoint.
                id=log[0][0]
                raw=store.db.execute("SELECT payload FROM "+v2.TABLE+" WHERE id=?",(id,)).fetchone()[0]
                import json
                row=json.loads(raw)
                row["receipt"]["proof"]="0"*128
                altered=tx.canonical(row)
                with store.db:
                    store.db.execute("UPDATE "+v2.TABLE+" SET payload=?,digest=? WHERE id=?",(altered,v2.sha(altered),id))
                with self.assertRaises(ValueError): v2.guard(self.src,store.db)
                with self.assertRaises(ValueError): v2.events(store.db)
            finally: store.close()


    def test_organic_and_mineral_refund_restore_original_donor_geometry(self):
        from services import shared_detritus_plan as organic, shared_boundary_flux as flux
        item={"kind":"feces","amount":3,"pos":{"$vec2":[1250,250]}}
        for root in (self.src,self.dst):
            store=WorldStore(root)
            try:
                snap=store.load();d=deepcopy(snap["data"])
                n=d["ecology"]["nutrients"]
                d["regionalEnvironment"]["waterColumn"]=[{"id":"surface","minDepth":0,"maxDepth":100,
                    "nutrients":n,"horizontalWeights":[.125]*8}]
                if root==self.src:
                    d["ecology"]["detritus"]=[deepcopy(item)]
                    b=d["balance"]
                    b["resourceLedger"]["detritusOpening"]+=3
                    b["materialLedger"]["totalOpening"]+=3
                    b["sixPoolGate"]["opening"]+=3
                    b["sixPoolGate"]["current"]+=3
                store.save(d,now=1000,expected_head=snap["snapshotId"])
            finally: store.close()
        baseline=self.read(self.src)["data"]
        geometry,grid=flux.cells({"data":baseline})
        mineral=[{"id":ident,"minDepth":top,"maxDepth":bottom,"amount":row[-1]*.05}
            for (ident,top,bottom),row in zip(geometry,grid)]
        stamp=1001
        for kind,rows,id in (("organic",[organic.particle(item,0,0)],"c"*64),("mineral",mineral,"d"*64)):
            with self.subTest(kind=kind):
                source=self.read(self.src);target=self.read(self.dst)
                offered=resource.offer(target,REPO,self.bk,self.pins,source=self.a,
                    source_scope=self.scopes[self.src],target_scope=self.scopes[self.dst],activation=self.activation,
                    id=id,kind=kind,rows=rows,source_index=0,now=stamp)
                debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},stamp)
                deadline=offered["body"]["expiresAt"]+resource.REFUSAL_GRACE
                for root in (self.src,self.dst):
                    store=WorldStore(root)
                    try:
                        snap=store.load();store.save(snap["data"],now=deadline,expected_head=snap["snapshotId"])
                    finally: store.close()
                rejected=self.apply(self.dst,self.bk,{"kind":"resource_refuse","debit":debit["debit"]},deadline)
                req={"kind":"resource_refund","debit":debit["debit"],"refusal":rejected["receipt"]}
                returned=self.apply(self.src,self.ak,req,deadline)
                self.assertEqual(returned,self.apply(self.src,self.ak,req,deadline+1))
                resource.read_refund(debit["debit"],returned["receipt"],self.pins)
                restored=self.read(self.src)["data"]
                self.assertEqual(restored["ecology"]["detritus"],[item])
                actual_geometry,actual_grid=flux.cells({"data":restored})
                self.assertEqual(actual_geometry,geometry)
                for actual,wanted in zip(actual_grid,grid):
                    for a,b in zip(actual,wanted): self.assertAlmostEqual(a,b)
                self.assertAlmostEqual(restored["balance"]["sixPoolGate"]["current"],
                    source["data"]["balance"]["sixPoolGate"]["current"])
                self.assertEqual(self.read(self.dst)["data"],target["data"])
                require_inventory(restored)
                stamp=deadline+1

    def test_refund_candidates_do_not_use_destination_seam_or_overfill(self):
        from services import shared_detritus_plan as organic, shared_boundary_flux as flux
        d=data(False);item={"kind":"detritus","amount":2,"pos":{"$vec2":[24,250]}}
        rows=[organic.particle(item,0,1)]
        result=organic.local_candidate(d,rows,source_index=1,direction="refund")
        self.assertEqual(result["data"]["ecology"]["detritus"],[item])
        self.assertNotEqual(item,rows[0]["arrival"])
        n=d["ecology"]["nutrients"]
        d["regionalEnvironment"]["waterColumn"]=[{"id":"surface","minDepth":0,"maxDepth":100,
            "nutrients":n,"horizontalWeights":[.125]*8}]
        payload=[{"id":"surface","minDepth":0,"maxDepth":100,"amount":.05}]
        result=flux.local_candidate(d,payload,source_index=1,direction="refund")
        _,before=flux.cells({"data":d});_,after=flux.cells(result)
        self.assertAlmostEqual(after[0][0]-before[0][0],.05)
        self.assertAlmostEqual(after[0][-1],before[0][-1])


    def test_three_automatic_resource_classes_share_one_settlement_journal(self):
        from services import shared_resource_auto as auto, shared_runtime, shared_boundary_flux as flux
        from services.shared_leave_status import summarize
        item={"kind":"feces","amount":2,"pos":{"$vec2":[1250,250]}}
        for root in (self.src,self.dst):
            store=WorldStore(root)
            try:
                before=store.load();d=deepcopy(before["data"])
                n=d["ecology"]["nutrients"]
                d["regionalEnvironment"].update(clock=0,seasonal=0,event="",waterColumn=[
                    {"id":"surface","minDepth":0,"maxDepth":100,"nutrients":n,"horizontalWeights":[.125]*8}])
                if root==self.src:
                    d["world"]["current"]={"$vec2":[4.5,0]}
                    d["ecology"]["detritus"]=[deepcopy(item)]
                    b=d["balance"]
                    b["resourceLedger"]["detritusOpening"]+=2
                    b["materialLedger"]["totalOpening"]+=2
                    b["sixPoolGate"]["opening"]+=2
                    b["sixPoolGate"]["current"]+=2
                store.save(d,now=1000,expected_head=before["snapshotId"])
            finally: store.close()
        opening=sum(self.read(root)["data"]["balance"]["sixPoolGate"]["current"] for root in (self.src,self.dst))
        stamp=1001
        for expected in ("stock","organic","mineral"):
            donor=self.read(self.src)
            source_data=donor["data"]
            _,desc=shared_runtime.project(donor,REPO,stamp)
            inventory={"source":self.a,"target":self.b,"sourceScope":self.scopes[self.src],
                "descriptor":desc,"stocks":{k:source_data["balance"]["stocks"][k] for k in stock.TRANSPORT},
                "boundary":auto.boundary_inventory(source_data,0)}
            offered=auto.select(self.dst,self.bk,self.pins,REPO,inventory,source_index=0,now=stamp,boundary=True)
            self.assertIsNotNone(offered)
            self.assertEqual(offered["body"]["kind"],expected)
            self.assertTrue(resource.is_automatic(offered["body"]))
            debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},stamp)
            credit=self.apply(self.dst,self.bk,{"kind":"resource_credit","debit":debit["debit"]},stamp+1)
            self.apply(self.src,self.ak,{"kind":"resource_settle","debit":debit["debit"],"receipt":credit["receipt"]},stamp+2)
            stamp+=3
            # Cold-archive every received terminal row between offers.
            # Rotation must still progress stock -> organic -> mineral.
            from services import shared_resource_archive as archive
            store=WorldStore(self.dst)
            try:
                snap=store.load()
                with patch.object(archive,"ACTIVE_THRESHOLD",1):
                    store.save(snap["data"],now=stamp,expected_head=snap["snapshotId"])
                self.assertEqual(v2.resource_capacity(v2.events(store.db),store.db),(0,0))
                self.assertTrue(archive.present(store.db))
            finally: store.close()
            for root in (self.src,self.dst): require_inventory(self.read(root)["data"])
            self.assertAlmostEqual(opening,sum(self.read(root)["data"]["balance"]["sixPoolGate"]["current"] for root in (self.src,self.dst)))
        status=summarize(self.src,Worlds(self.src).context(),self.pins)
        self.assertEqual(status["verifiedDeliveries"],3)
        self.assertEqual(status["historyCapacity"],v2.MAX_EVENTS+v2.MAX_RESOURCE_EVENTS)
        self.assertEqual({k:v["delivered"] for k,v in status["resourceBreakdown"].items()},
            {"stock":1,"organic":1,"mineral":1})
        untrusted=summarize(self.src,Worlds(self.src).context(),{})
        self.assertEqual(untrusted["pendingExports"],3)
        self.assertEqual(untrusted["unverifiedReceipts"],3)

    def test_receiver_boundary_capacity_fits_unsigned_rows(self):
        from services import shared_resource_auto as auto, shared_detritus_plan as organic
        d=deepcopy(self.read(self.dst)["data"])
        particles=[organic.particle({"kind":"feces","amount":1,"pos":{"$vec2":[1250,250+i]}},i,0) for i in range(4)]
        d["ecology"]["detritus"]=[particles[0]["arrival"]]*(organic.MAX_PARTICLES-2)
        self.assertEqual(auto.receiver_boundary_rows(d,"organic",particles),particles[:2])
        d["ecology"]["detritus"] += [particles[0]["arrival"]]*2
        self.assertEqual(auto.receiver_boundary_rows(d,"organic",particles),[])
        rows=[{"id":"surface","minDepth":0,"maxDepth":100,"amount":.4},
              {"id":"deep","minDepth":100,"maxDepth":200,"amount":.6}]
        geometry=[("surface",0,100),("deep",100,200)]
        d["ecology"]["nutrients"]=99.5
        with patch.object(auto.flux,"cells",return_value=(geometry,[[49.75],[49.75]])):
            fitted=auto.receiver_boundary_rows(d,"mineral",rows)
            self.assertEqual(len(fitted),2)
            self.assertLess(sum(r["amount"] for r in fitted),.5)
            self.assertAlmostEqual(fitted[0]["amount"]/fitted[1]["amount"],2/3)
            self.assertEqual(rows[0]["amount"],.4)
            d["ecology"]["nutrients"]=100
            self.assertEqual(auto.receiver_boundary_rows(d,"mineral",rows),[])
            self.assertEqual(auto.receiver_boundary_rows(d,"mineral",list(reversed(rows))),[])

    def test_integrated_boundary_budget_is_consumed_only_on_exact_debit(self):
        from services import shared_resource_auto as auto, shared_boundary_flux as flux
        d=deepcopy(self.read(self.src)["data"])
        d["world"]["current"]={"$vec2":[4.5,0]}
        n=d["ecology"]["nutrients"]
        regional=d["regionalEnvironment"]
        regional["waterColumn"]=[{"id":"surface","minDepth":0,"maxDepth":100,
            "nutrients":n,"horizontalWeights":[.125]*8}]
        legacy=auto.boundary_inventory(d,0)["mineral"]
        self.assertTrue(legacy)
        row={**legacy[0],"amount":legacy[0]["amount"]/2}
        regional["sharedBoundaryBudget"]={"version":1,"direction":0,"rows":[row]}
        proposal=auto.boundary_inventory(d,0)["mineral"]
        self.assertEqual(proposal,[row])
        body={"kind":"mineral","rows":proposal,"sourceIndex":0,
              "mass":resource.payload("mineral",proposal,0)[1],"autoBoundary":True}
        before=deepcopy(d)
        after=resource.candidate(d,body,"debit")
        self.assertEqual(d,before)
        self.assertEqual(after["regionalEnvironment"]["sharedBoundaryBudget"]["rows"][0]["amount"],0)
        self.assertEqual(auto.boundary_inventory(after,0)["mineral"],[])
        with self.assertRaisesRegex(ValueError,"current budget"):
            resource.candidate(after,body,"debit")
        self.assertAlmostEqual(d["ecology"]["nutrients"]-after["ecology"]["nutrients"],row["amount"])
        refunded=resource.candidate(after,body,"refund")
        self.assertAlmostEqual(refunded["ecology"]["nutrients"],d["ecology"]["nutrients"])
        self.assertEqual(refunded["regionalEnvironment"]["sharedBoundaryBudget"]["rows"][0]["amount"],0)
        regional["sharedBoundaryBudget"]["direction"]=1
        self.assertEqual(auto.boundary_inventory(d,0)["mineral"],[])
        regional["sharedBoundaryBudget"]["direction"]=0
        regional["sharedBoundaryBudget"]["rows"][0]["amount"]=float("nan")
        geometry,_=flux.cells({"data":before})
        with self.assertRaises(ValueError): flux.shared_budget(d,0,geometry)
        from services.world_store import validate
        validate(before)
        for change in ({"direction":True},{"direction":-1},{"rows":[]},
                       {"rows":[{**row,"maxDepth":101}]},{"rows":[{**row,"amount":11}]}):
            bad=deepcopy(before)
            bad["regionalEnvironment"]["sharedBoundaryBudget"].update(change)
            with self.assertRaises(ValueError): validate(bad)


    def test_automatic_boundary_direction_and_receiver_opt_in(self):
        from services import shared_resource_auto as auto
        d=deepcopy(self.read(self.src)["data"])
        d["regionalEnvironment"].update(clock=0,seasonal=0,event="")
        d["world"]["current"]={"$vec2":[2.5,0]}
        n=d["ecology"]["nutrients"]
        d["regionalEnvironment"]["waterColumn"]=[{"id":"surface","minDepth":0,"maxDepth":100,
            "nutrients":n,"horizontalWeights":[.125]*8}]
        self.assertGreater(resource.boundary_fraction(d,0),0)
        self.assertEqual(resource.boundary_fraction(d,1),0)
        view=auto.boundary_inventory(d,0)
        self.assertEqual(auto.validate_boundary(view,0),view)
        with self.assertRaises(ValueError): auto.validate_boundary(view,1)
        d["regionalEnvironment"]["clock"]=0  # actual scene velocity wins
        d["world"]["current"]={"$vec2":[-3.5,0]}
        self.assertEqual(resource.boundary_fraction(d,0),0)
        self.assertGreater(resource.boundary_fraction(d,1),0)
        d["regionalEnvironment"]["event"]="storm"
        d["world"]["current"]={"$vec2":[-9.0,2.0]}
        self.assertAlmostEqual(resource.boundary_fraction(d,1),4.5/320)
        d["world"]["current"]={"$vec2":[0,3.0]}
        self.assertEqual(auto.boundary_inventory(d,1),{"sourceIndex":1,"organic":[],"mineral":[]})
        d["world"].pop("current")
        self.assertEqual(resource.boundary_fraction(d,1),0)
        d["world"]["current"]={"$vec2":[True,0]}
        self.assertEqual(resource.boundary_fraction(d,0),0)


    def test_terminal_archive_preserves_checkpoint_and_duplicate_replay(self):
        from services import shared_resource_archive as archive, shared_v2_capsule as cap
        offered=self.offered()
        stamp=1001
        debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},stamp)
        credit=self.apply(self.dst,self.bk,{"kind":"resource_credit","debit":debit["debit"]},stamp+1)
        settle_request={"kind":"resource_settle","debit":debit["debit"],"receipt":credit["receipt"]}
        settled=self.apply(self.src,self.ak,settle_request,stamp+2)
        store=WorldStore(self.src)
        try:
            old=store.load()
            before=v2.events(store.db)
            # Representation-only compaction in a rolled-back transaction.
            with patch.object(archive,"ACTIVE_THRESHOLD",2):
                store.db.execute("BEGIN IMMEDIATE")
                self.assertEqual(archive.compact(store.db,v2.TABLE),2)
                self.assertEqual(v2.events(store.db),before)
                self.assertTrue(v2.guard(self.src,store.db))
                self.assertEqual(journal.existing(store.db,"resource_debit",self.id),debit)
                store.db.rollback()
                self.assertFalse(archive.present(store.db))
                store.save(old["data"],now=stamp+3,expected_head=old["snapshotId"])
            self.assertTrue(archive.present(store.db))
            self.assertEqual(v2.events(store.db),before)
            self.assertEqual(v2.resource_capacity(before,store.db),(0,0))
            self.assertEqual(journal.existing(store.db,"resource_settle",self.id),settled)
        finally: store.close()
        self.assertEqual(self.apply(self.src,self.ak,settle_request,stamp+4),settled)
        self.assertEqual(self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},stamp+4),debit)
        # A new transaction may proceed despite the retained archive.
        next_body={**offered["body"],"id":"9"*64,"issuedAt":stamp+4,"expiresAt":stamp+4+resource.OFFER_SECONDS}
        next_offer=cap.signed(resource.DOMAIN+"offer",next_body,self.bk)
        next_debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":next_offer},stamp+4)
        store=WorldStore(self.src)
        try:
            before=v2.events(store.db)
            with patch.object(archive,"ACTIVE_THRESHOLD",1):
                store.db.execute("BEGIN IMMEDIATE")
                self.assertEqual(archive.compact(store.db,v2.TABLE),0)
                store.db.rollback()
            self.assertEqual(v2.resource_capacity(before,store.db),(1,1))
            self.assertEqual(journal.existing(store.db,"resource_debit","9"*64),next_debit)
            # Corrupted compressed bytes cannot be hidden under the old digest.
            with store.db:
                store.db.execute("UPDATE "+archive.TABLE+" SET payload=? WHERE id=?",(b"broken",debit["id"]))
            with self.assertRaises(ValueError): v2.guard(self.src,store.db)
        finally: store.close()


    def test_resource_missing_invitation_recovered_and_historic_terminal_proof(self):
        import ipaddress
        import threading
        from services import shared_escrow_recovery as recovery, shared_tls as tls, shared_resource_link as link
        from services import shared_v2_capsule as cap
        from deployment.shared_v2_delivery import recover_donor_offer, recover_receiver_offer
        offered=self.offered()
        debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},1001)
        self.assertEqual(recovery.pending(self.src,self.ak,self.pins,self.b,"resource"),debit["debit"])
        donor_cfg={"resourceDiscoverPath":str(self.root/"lost-resource-offer.json")}
        donor_fc={"identityRoot":str(self.root/"a"),"peerCertificate":tls.certificate(self.root/"b")[3].read_text()}
        self.assertEqual(recover_donor_offer(self.src,donor_cfg,donor_fc,lambda:True,"resource"),offered)
        receiver_fc={"identityRoot":str(self.root/"b"),"peerCertificate":tls.certificate(self.root/"a")[3].read_text()}
        net=ipaddress.IPv4Network("192.168.1.0/24")
        endpoint=link.InventoryEndpoint(self.src,self.root/"a",tls.Trust([donor_fc["peerCertificate"]]),net,REPO,lambda:True)
        from services.shared_terminal_link import Listener
        with patch.object(link.peer,"private_endpoint",return_value="127.0.0.1"):
            server=Listener(endpoint,"127.0.0.1",0)
            worker=threading.Thread(target=server.serve,daemon=True);worker.start()
            try:
                cfg={"resourceAutoTargetPath":str(self.root/"lost-target.json"),"peerAddress":"127.0.0.1","peerPort":server.port}
                self.assertEqual(recover_receiver_offer(cfg,net,receiver_fc,lambda:True,"resource"),offered)
                self.assertEqual(recover_receiver_offer(cfg,net,receiver_fc,lambda:True,"resource",master=self.dst),offered)
                self.assertIsNone(recovery.fetch(receiver_fc["identityRoot"],tls.Trust([receiver_fc["peerCertificate"]]),
                    net,"127.0.0.1",server.port,"resource",target_scope="0"*64))
                with self.assertRaisesRegex(ValueError,"target scope"):
                    recovery.read_payload(debit["debit"],"resource",self.a,self.b,self.pins,target_scope="0"*64)
                credit=self.apply(self.dst,self.bk,{"kind":"resource_credit","debit":debit["debit"]},1002)
                self.apply(self.src,self.ak,{"kind":"resource_settle","debit":debit["debit"],"receipt":credit["receipt"]},1003)
                self.assertIsNone(recover_receiver_offer(cfg,net,receiver_fc,lambda:True,"resource"))
                query={"kind":"resource_settled_v2","id":self.id,"offerDigest":cap.hash_value(offered)}
                proof=recovery.historical(endpoint,query,"resource")
                self.assertEqual(cap.verify("resource-v2-settled",proof,self.a,self.pins)["receiptDigest"],cap.hash_value(credit["receipt"]))
                target=link.Endpoint(self.dst,self.root/"b",tls.Trust([receiver_fc["peerCertificate"]]),offered,net,REPO,confirmation=v2.CONFIRM,policy_guard=lambda:True)
                self.assertEqual(target.confirm_settled("127.0.0.1",server.port),proof)
                with self.assertRaises(ValueError): recovery.historical(endpoint,{**query,"offerDigest":"0"*64},"resource")
            finally: server.close();worker.join(7)
        self.assertEqual(self.read(self.src)["data"]["balance"]["stocks"]["krill"],85)
        self.assertEqual(self.read(self.dst)["data"]["balance"]["stocks"]["krill"],35)


    def test_native_carcass_particle_transport_and_refund(self):
        from services import shared_detritus_plan as organic, shared_resource_auto as auto
        item={"kind":"carcass","amount":12.5,"pos":{"$vec2":[1250,250]}}
        store=WorldStore(self.src)
        try:
            snap=store.load();d=deepcopy(snap["data"]);b=d["balance"]
            d["ecology"]["detritus"]=[deepcopy(item)]
            d["world"]["current"]={"$vec2":[4.5,0]}
            d["regionalEnvironment"]["clock"]=0
            d["regionalEnvironment"]["seasonal"]=0
            d["regionalEnvironment"]["event"]=""
            b["resourceLedger"]["detritusOpening"]+=item["amount"]
            b["materialLedger"]["totalOpening"]+=item["amount"]
            b["sixPoolGate"]["opening"]+=item["amount"]
            b["sixPoolGate"]["current"]+=item["amount"]
            store.save(d,now=1000,expected_head=snap["snapshotId"])
        finally: store.close()
        source=self.read(self.src)["data"];target=self.read(self.dst)["data"]
        row=organic.particle(item,0,0)
        self.assertEqual(auto.boundary_inventory(source,0)["organic"],[row])
        self.assertTrue(resource.automatic_organic_budget([row],12.5))
        self.assertFalse(resource.automatic_organic_budget([{**row,"kind":"feces"}],12.5))
        self.assertFalse(resource.automatic_organic_budget([row,row],25))
        self.assertEqual(resource.payload("organic",[row],0),([row],12.5))
        before=sum(x["balance"]["sixPoolGate"]["current"] for x in (source,target))
        def offer(id,stamp):
            return resource.offer(self.read(self.dst),REPO,self.bk,self.pins,source=self.a,
                source_scope=self.scopes[self.src],target_scope=self.scopes[self.dst],activation=self.activation,
                id=id,kind="organic",rows=[row],source_index=0,now=stamp,auto_boundary=True)
        first=offer("c"*64,1001)
        debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":first},1001)
        self.assertEqual(self.read(self.src)["data"]["ecology"]["detritus"],[])
        deadline=first["body"]["expiresAt"]+resource.REFUSAL_GRACE
        for root in (self.src,self.dst):
            store=WorldStore(root)
            try:
                snap=store.load();store.save(snap["data"],now=deadline,expected_head=snap["snapshotId"])
            finally: store.close()
        refusal=self.apply(self.dst,self.bk,{"kind":"resource_refuse","debit":debit["debit"]},deadline)
        refund={"kind":"resource_refund","debit":debit["debit"],"refusal":refusal["receipt"]}
        restored=self.apply(self.src,self.ak,refund,deadline)
        self.assertEqual(self.apply(self.src,self.ak,refund,deadline+1),restored)
        self.assertEqual(self.read(self.src)["data"]["ecology"]["detritus"],[item])
        second=offer("d"*64,deadline+1)
        debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":second},deadline+1)
        credit={"kind":"resource_credit","debit":debit["debit"]}
        received=self.apply(self.dst,self.bk,credit,deadline+2)
        self.assertEqual(self.apply(self.dst,self.bk,credit,deadline+3),received)
        self.apply(self.src,self.ak,{"kind":"resource_settle","debit":debit["debit"],"receipt":received["receipt"]},deadline+3)
        after=[self.read(root)["data"] for root in (self.src,self.dst)]
        self.assertEqual(after[0]["ecology"]["detritus"],[])
        self.assertEqual(after[1]["ecology"]["detritus"],[row["arrival"]])
        self.assertAlmostEqual(sum(d["balance"]["sixPoolGate"]["current"] for d in after),before)
        for d in after:
            self.assertEqual(d["world"]["creatures"],[])
            require_inventory(d)


    def test_automatic_multi_stock_batch_preserves_aggregate_mass_and_replay(self):
        from services import shared_resource_auto as auto
        store=WorldStore(self.src)
        try:
            opening=store.load()
            addition=[{"id":char*64,"stock":kind,"amount":100}
                      for char,kind in (("d","phyto"),("e","zoo"))]
            candidate=stock.local_candidate(opening["data"],addition,direction="credit")
            store.save(candidate["data"],now=1000,expected_head=opening["snapshotId"])
        finally: store.close()
        before=[self.read(root) for root in (self.src,self.dst)]
        donor={k:before[0]["data"]["balance"]["stocks"][k] for k in stock.TRANSPORT}
        rows=auto.choose(before[1]["data"],donor,self.id)
        self.assertEqual({r["stock"] for r in rows},set(stock.TRANSPORT))
        self.assertEqual(sum(r["amount"] for r in rows),resource.AUTO_BATCH)
        self.assertEqual(rows,auto.choose(before[1]["data"],dict(reversed(list(donor.items()))),self.id))
        narrow=deepcopy(before[1]["data"])
        narrow["balance"]["importUsed"]=stock.IMPORT_LIMIT-1.5
        partial=auto.choose(narrow,donor,self.id)
        self.assertEqual(len(partial),1)
        self.assertEqual(partial[0]["amount"],1.5)
        offered=resource.offer(before[1],REPO,self.bk,self.pins,source=self.a,
            source_scope=self.scopes[self.src],target_scope=self.scopes[self.dst],
            activation=self.activation,id=self.id,kind="stock",rows=rows,
            source_index=0,now=1001,auto_stock=True)
        debit=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":offered},1001)
        req={"kind":"resource_credit","debit":debit["debit"]}
        received=self.apply(self.dst,self.bk,req,1002)
        self.assertEqual(self.apply(self.dst,self.bk,req,1003),received)
        self.apply(self.src,self.ak,{"kind":"resource_settle","debit":debit["debit"],"receipt":received["receipt"]},1003)
        after=[self.read(root) for root in (self.src,self.dst)]
        for row in rows:
            k=row["stock"];amount=row["amount"]
            self.assertAlmostEqual(before[0]["data"]["balance"]["stocks"][k]-after[0]["data"]["balance"]["stocks"][k],amount)
            self.assertAlmostEqual(after[1]["data"]["balance"]["stocks"][k]-before[1]["data"]["balance"]["stocks"][k],amount)
        for old,new in zip(before,after):
            self.assertEqual(old["data"]["world"],new["data"]["world"])
            require_inventory(new["data"])
        self.assertAlmostEqual(sum(s["data"]["balance"]["sixPoolGate"]["current"] for s in before),
                               sum(s["data"]["balance"]["sixPoolGate"]["current"] for s in after))


    def test_pending_resource_recovery_distinguishes_two_target_worlds(self):
        from services import shared_escrow_recovery as recovery
        first=self.offered()
        a=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":first},1001)["debit"]
        other=self.root/"other-target"
        store=WorldStore(other)
        try: store.save(self.read(self.dst)["data"],now=1000)
        finally: store.close()
        other_scope=v2.enroll(other,self.bk,confirmation=v2.CONFIRM)["scope"]
        self.assertNotEqual(other_scope,self.scopes[self.dst])
        second=resource.offer(self.read(other),REPO,self.bk,self.pins,source=self.a,
            source_scope=self.scopes[self.src],target_scope=other_scope,activation=v2.target_activation(other),
            id="e"*64,kind="stock",rows=[{"id":"f"*64,"stock":"krill","amount":2}],
            source_index=0,now=1001)
        b=self.apply(self.src,self.ak,{"kind":"resource_debit","offer":second},1001)["debit"]
        self.assertEqual(recovery.pending(self.src,self.ak,self.pins,self.b,"resource",target_scope=self.scopes[self.dst]),a)
        self.assertEqual(recovery.pending(self.src,self.ak,self.pins,self.b,"resource",target_scope=other_scope),b)
        self.assertIsNone(recovery.pending(self.src,self.ak,self.pins,self.b,"resource",target_scope="0"*64))
        self.assertEqual(self.read(self.src)["data"]["balance"]["stocks"]["krill"],83)
        self.assertEqual(self.read(self.dst)["data"]["balance"]["stocks"]["krill"],20)
        self.assertEqual(self.read(other)["data"]["balance"]["stocks"]["krill"],20)


    def test_automatic_boundary_does_not_starve_large_carcass_behind_small_particles(self):
        from services import shared_resource_auto as auto, shared_detritus_plan as organic
        d=deepcopy(self.read(self.src)["data"])
        d["regionalEnvironment"].update(clock=0,seasonal=0,event="")
        d["world"]["current"]={"$vec2":[2.5,0]}
        small=[{"kind":"feces","amount":1,"pos":{"$vec2":[1250,250+i]}} for i in range(4)]
        carcass={"kind":"carcass","amount":12.5,"pos":{"$vec2":[1250,300]}}
        d["ecology"]["detritus"]=small+[carcass]
        view=auto.boundary_inventory(d,0)
        self.assertEqual(view["organic"],[organic.particle(carcass,4,0)])
        self.assertEqual(auto.validate_boundary(view,0),view)
        d["ecology"]["detritus"]=small
        self.assertEqual(len(auto.boundary_inventory(d,0)["organic"]),4)
