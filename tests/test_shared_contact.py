import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from services import shared_contact as contact, shared_v2_store as v2, shared_identity as keys
from services.world_store import WorldStore
from services.shared_transfer_plan import totals
from test_shared_transfer_lab import data,REPO,UID
from test_shared_boundary_encounter import OTHER


class IndependentContactTests(unittest.TestCase):
    def setUp(self):
        self.setup_pair()

    def setup_pair(self,prey_species="seal"):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.src=self.root/"source";self.dst=self.root/"target"
        self.ak,self.a,ap=keys.device(self.root/"a");self.bk,self.b,bp=keys.device(self.root/"b")
        self.pins={self.a:ap,self.b:bp}
        self.side=contact.seam(self.a,self.b)
        self.activation={"worldId":"legacy","worldEpoch":1,"controlRevision":0}
        x,y=1245 if self.side=="left" else 35,20 if self.side=="left" else 1260
        for root,key,species,shape,id,pos in ((self.src,self.ak,"orca","orca",UID,x),(self.dst,self.bk,prey_species,"seal",OTHER,y)):
            value=data(True)
            row=value["world"]["creatures"][0]
            row.update(uuid=id,pos={"$vec2":[pos,300]},health=90.0,energy=80.0,stress=10.0,satiety=70.0,
                       stage="adult",protected=False,favorite=False,companion_name="",brooding=False,partner_uuid="",
                       action="cruise",combat_recover_until=0,combat_strike_until=0,
                       health_history={"damage":{},"burden":{},"recovery":0.0,"last":""})
            row["spec"].update(id=species,shape=shape,min_y=45,max_y=490)
            lineage=value["life"]["lineage"].pop(UID);lineage.update(uuid=id,species_id=species)
            value["life"]["lineage"][id]=lineage
            value["balance"]["bodyShadowMasses"][id]=value["balance"]["bodyShadowMasses"].pop(UID)
            value["ecology"].update(predation_enabled=True,quality=90.0,oxygen=90.0)
            store=WorldStore(root)
            try: store.save(value,now=1000)
            finally: store.close()
            v2.enroll(root,key,confirmation=v2.CONFIRM)
        self.source=self.auth(self.src);self.target=self.auth(self.dst)

    def auth(self,root):
        store=WorldStore(root,readonly=True)
        try: return v2.guard(root,store.db)
        finally: store.close()

    def load(self,root):
        store=WorldStore(root,readonly=True)
        try: return store.load()
        finally: store.close()

    def offer(self):
        snap=self.load(self.dst)
        pos=self.load(self.src)["data"]["world"]["creatures"][0]["pos"]["$vec2"]
        value=contact.make_offer(snap,REPO,self.bk,self.pins,self.target,self.activation,self.a,
            self.source["scope"],UID,"pursuit",pos,"a"*64,1001)
        self.assertIsNotNone(value)
        return value

    def frame(self,root,key,auth,request,now):
        store=WorldStore(root)
        try:
            before=store.load()
            after,event=contact.prepare(store,request,key,self.pins,REPO,auth,now,self.activation)
            if after is not None:
                store.save(after,now=now,expected_head=before["snapshotId"],_v2_event=event)
            return event
        finally: store.close()

    def test_cooperative_terminal_signed_exact_action_and_deadline(self):
        from unittest.mock import patch
        from services import shared_capture_receipt as execution,shared_v2_capsule as cap
        attempt={"fixture":"paid"}
        d={"at":1005.}
        b={"version":7,"source":self.a,"target":self.b,"expiresAt":1040.,
            "certificate":{"plan":{"request":"d"*64,"expiresAt":1022.}}}
        body={"version":1,"attemptDigest":cap.hash_value(attempt),"aggregate":execution.aggregate_id(b),
            "at":1022.,"outcome":"hit","nativeOutcome":"killed","evidenceKey":"e"*64,"snapshotId":8}
        def sign(value,key=self.bk):
            return cap.signed(execution.COOPERATIVE_TERMINAL_DOMAIN,value,key)
        with patch.object(contact,"read_attempt",return_value=(d,b)):
            self.assertEqual(execution.verify_cooperative_terminal(sign(body),attempt,self.pins),body)
            with self.assertRaises(ValueError): execution.verify_cooperative_terminal(sign(body,self.ak),attempt,self.pins)
            with self.assertRaises(ValueError): execution.verify_cooperative_terminal(sign({**body,"attemptDigest":"a"*64}),attempt,self.pins)
            with self.assertRaises(ValueError): execution.verify_cooperative_terminal(sign({**body,"nativeOutcome":"unconfirmed"}),attempt,self.pins)
            miss={**body,"outcome":"miss","nativeOutcome":"not_admitted"}
            self.assertEqual(execution.verify_cooperative_terminal(sign(miss),attempt,self.pins),miss)
            with self.assertRaises(ValueError): execution.verify_cooperative_terminal(sign({**miss,"at":1021.}),attempt,self.pins)
            cancelled={**miss,"nativeOutcome":"not_executed","at":1006.}
            self.assertEqual(execution.verify_cooperative_terminal(sign(cancelled),attempt,self.pins),cancelled)

    def test_consumed_aggregate_requires_permanent_terminal(self):
        from unittest.mock import patch
        from services import shared_capture_receipt as execution,shared_group_decision as decision
        from services import shared_resource_journal as resource,shared_v2_capsule as cap
        ident="a"*64;plan={"request":"b"*64}
        intent={"aggregate":ident}
        before={"world":{"creatures":[{"uuid":OTHER,"sharedCapture":intent}]},"life":{"events":[]}}
        after={"world":{"creatures":[{"uuid":OTHER}]},"life":{"events":[]}}
        def retained(db,id,kind):
            return {"fixture":True} if id==ident else None
        with patch.object(v2,"existing",side_effect=retained),patch.object(resource,"enrollment",return_value={}),patch.object(decision,"verify_actions_event",return_value=plan):
            with self.assertRaisesRegex(ValueError,"exactly one terminal"):
                execution.terminal_candidates(None,before,after,None,1006.)
            e={"type":"creature.eco.shared_injury","uuid":OTHER,"sharedRequest":plan["request"],
                "sharedAggregate":ident,"sharedOutcome":"injured"}
            after["life"]["events"]=[e]
            rows=execution.terminal_candidates(None,before,after,None,1006.)
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["eventDigest"],cap.hash_value(e))
            self.assertEqual(rows[0]["id"],execution.terminal_id(ident))
            self.assertEqual(rows,execution.terminal_candidates(None,before,after,None,1006.))
            with self.assertRaisesRegex(ValueError,"wire frame"):
                execution.terminal_candidates(None,before,after,{"kind":"other"},1006.)

    def test_cooperative_disabled_does_not_enqueue_or_admit(self):
        import os
        from unittest.mock import Mock,patch
        from services import shared_contact_link as link,shared_v2_frame as frame
        context=Mock()
        with patch.dict(os.environ,{},clear=True),patch.object(link.frame,"enqueue") as enqueue:
            self.assertFalse(link.queue_cooperative_actions(context,self.bk,{}, {},lambda:True))
            enqueue.assert_not_called()
            with self.assertRaisesRegex(ValueError,"not enabled"):
                frame.request_pins({"kind":"cooperative_actions"},self.bk,self.pins)
        context.group_round.assert_not_called()

    def test_cooperative_scheduler_disabled_never_accesses_world(self):
        from unittest.mock import Mock,patch
        from services import shared_contact_link as link
        with patch.dict("os.environ",{},clear=True):
            context=Mock()
            self.assertFalse(link.cooperative_tick(context,None,None,None,lambda:True))
            self.assertFalse(link.remember_cooperative_proposal(context,None,None,None,{},lambda:True,1000))
            context.root.assert_not_called()

    def test_cooperative_action_deadline_does_not_imply_result(self):
        d={"at":1005.}
        b={"version":7,"expiresAt":1040.,"certificate":{"plan":{"expiresAt":1022.}}}
        self.assertEqual(contact.cooperative_action_deadline(d,b),1022.)
        b["certificate"]["plan"]["expiresAt"]=1030.
        self.assertEqual(contact.cooperative_action_deadline(d,b),1025.)
        b["expiresAt"]=1010.
        self.assertEqual(contact.cooperative_action_deadline(d,b),1010.)
        b["version"]=5
        with self.assertRaises(ValueError): contact.cooperative_action_deadline(d,b)

    def test_legacy_counter_result_is_conservative_and_replay_stable(self):
        from unittest.mock import patch
        from services import shared_capture_receipt as execution,shared_v2_capsule as cap
        ack={"kind":"contact_ack","attempt":{"fixture":"attempt"},"result":{"fixture":"terminal"}}
        authority={"aggregate":"a"*64,"subject":UID,"owner":self.a,"scope":self.source["scope"],
            "authorization":"b"*64,"units":8400000,"issuedAt":1000.,"expiresAt":1120.}
        with patch.object(contact,"verify",return_value=({},{"version":7},None,self.pins)),patch.object(execution,"counter_authority",return_value=authority):
            body=execution.legacy_counter_body(ack)
            self.assertEqual(body["status"],"legacy_unconfirmed")
            self.assertIsNone(body["before"]);self.assertIsNone(body["after"])
            self.assertNotIn("counterReceipt",ack)
            self.assertEqual(body,execution.legacy_counter_body(ack))
            proof=cap.signed(execution.COUNTER_DOMAIN,body,self.ak)
            self.assertEqual(execution.verify_counter_receipt(proof,ack["attempt"],ack["result"],self.pins),body)
            with self.assertRaises(ValueError):
                execution.verify_counter_receipt(cap.signed(execution.COUNTER_DOMAIN,{**body,"after":86.},self.ak),ack["attempt"],ack["result"],self.pins)

    def test_counter_residency_binding_survives_snapshot_pruning(self):
        import sqlite3
        from services import shared_capture_receipt as execution
        db=sqlite3.connect(":memory:")
        try:
            attempt={"body":{"transition":{"head":8}}}
            authority={"subject":UID}
            self.assertTrue(execution.counter_same_residency(db,attempt,authority))
            db.execute("CREATE TABLE shared_v2_movement_binding(subject TEXT,snapshot_id INTEGER)")
            db.execute("INSERT INTO shared_v2_movement_binding VALUES(?,?)",(UID,7))
            self.assertTrue(execution.counter_same_residency(db,attempt,authority))
            db.execute("INSERT INTO shared_v2_movement_binding VALUES(?,?)",(UID,9))
            self.assertFalse(execution.counter_same_residency(db,attempt,authority))
        finally: db.close()

    def test_counter_candidate_is_nonlethal_and_expiry_is_terminal(self):
        from services import shared_capture_receipt as execution
        authority={"aggregate":"a"*64,"subject":UID,"owner":self.a,"scope":self.source["scope"],
            "authorization":"b"*64,"units":8400000,"issuedAt":1000.,"expiresAt":1120.}
        data=self.load(self.src)["data"]
        row=next(r for r in data["world"]["creatures"] if r["uuid"]==UID)
        row["health"]=90.
        from unittest.mock import patch
        with patch.object(contact,"compatible",return_value=True):
            after,body=execution.counter_candidate(data,authority,1001.)
            self.assertEqual(body["status"],"applied")
            self.assertEqual(body["after"],86.)
            self.assertEqual(row["health"],90.)
            unchanged,unavailable=execution.counter_candidate(data,authority,1001.,same_residency=False)
            self.assertEqual(unchanged,data)
            self.assertEqual(unavailable["status"],"unavailable")
            self.assertEqual(next(r for r in after["world"]["creatures"] if r["uuid"]==UID)["health"],86.)
            row["health"]=43.
            _,body=execution.counter_candidate(data,authority,1001.)
            self.assertEqual(body["after"],43.)
        after,body=execution.counter_candidate(data,authority,1120.)
        self.assertEqual(after,data)
        self.assertEqual(body["status"],"expired")

    def test_retained_defense_result_distinguishes_remote_counter(self):
        from services import shared_capture_receipt as execution
        guard="00000000-0000-4000-8000-000000000008"
        plan={"version":2,"target":{"owner":self.b},"members":[{"owner":self.a,"subject":UID}],
            "defense":{"protected":OTHER,"threat":UID,"members":[{"subject":guard,"role":"intercept"}]}}
        result={"protected":OTHER,"threat":UID,"contributions":[{"subject":guard,"units":8400000}],
                "counterState":"remote_unexecuted","counter":None}
        self.assertEqual(execution.verify_defense_result(result,plan),result)
        with self.assertRaises(ValueError): execution.verify_defense_result({**result,"counterState":"applied"},plan)
        local=deepcopy(plan);local["members"][0]["owner"]=self.b
        actual={**result,"counterState":"applied","counter":{"subject":UID,"before":90.,"after":86.}}
        self.assertEqual(execution.verify_defense_result(actual,local),actual)
        invalid=deepcopy(actual);invalid["counter"]["after"]=85.
        with self.assertRaises(ValueError): execution.verify_defense_result(invalid,local)

    def test_cooperative_defense_roster_binds_threat_and_victim(self):
        from services import shared_group_decision as decision
        plan={"version":2,"kind":"hunt","request":"a"*64,"round":{"digest":"b"*64,"term":1,
            "membershipEpoch":"c"*64,"members":sorted([self.a,self.b])},
            "issuedAt":1000,"expiresAt":1020,"target":{"owner":self.b,"scope":self.target["scope"],"subject":OTHER,"species":"seal"},
            "members":sorted([{"owner":self.a,"scope":self.source["scope"],"subject":UID,"species":"orca","role":"lead"},
                {"owner":self.b,"scope":self.target["scope"],"subject":"00000000-0000-4000-8000-000000000007","species":"orca","role":"pursue"}],
                key=lambda m:(m["owner"],m["scope"],m["subject"])),
            "defense":{"protected":OTHER,"threat":UID,"members":[{"owner":self.a,"scope":self.source["scope"],
                "subject":"00000000-0000-4000-8000-000000000008","species":"humpback_whale","role":"intercept"}]}}
        self.assertEqual(decision.validate_plan(plan),{self.a:self.source["scope"],self.b:self.target["scope"]})
        for key in ("protected","threat"):
            invalid=deepcopy(plan);invalid["defense"][key]="00000000-0000-4000-8000-000000000009"
            with self.assertRaises(ValueError): decision.validate_plan(invalid)
        invalid=deepcopy(plan);invalid["defense"]["members"][0]["subject"]=UID
        with self.assertRaises(ValueError): decision.validate_plan(invalid)

    def test_cooperative_transport_reads_committed_action_only(self):
        from unittest.mock import Mock,patch
        from services import shared_contact_link as link,shared_group_decision as decision
        sock=Mock();sock.selected_alpn_protocol.return_value=link.ALPN_COOPERATIVE
        ctx=Mock();guard=lambda:True;local=(self.bk,self.b,self.pins[self.b])
        request={"kind":"cooperative_action","nonce":"a"*64,"offer":{}}
        with patch.object(link.tls,"receive",return_value=request),patch.object(link,"cooperative_action",return_value=None),patch.object(link.tls,"send") as send:
            link.reply(ctx,sock,local,self.a,self.pins,guard)
            self.assertEqual(send.call_args.args[1],{"kind":"cooperative_action_result","nonce":"a"*64,"attempt":None})
        ctx.queue.assert_not_called()
        with patch.object(link.tls,"receive",return_value=request),patch.object(link,"cooperative_action",return_value={"proof":"fixture"}),patch.object(link.tls,"send") as send:
            link.reply(ctx,sock,local,self.a,self.pins,guard)
            self.assertEqual(send.call_args.args[1]["attempt"],{"proof":"fixture"})
        ctx.queue.assert_not_called()

    def test_cooperative_action_set_requires_exact_paid_participants(self):
        from services import shared_group_decision as decision, shared_v2_capsule as cap
        third_key,third,third_pub=keys.device(self.root/"c")
        pins={**self.pins,third:third_pub}
        local="00000000-0000-4000-8000-000000000003"
        plan={"version":1,"kind":"hunt","round":{"digest":"f"*64,"membershipEpoch":"e"*64,
            "term":1,"members":sorted(pins)},"request":"d"*64,
            "target":{"owner":self.b,"scope":self.target["scope"],"subject":OTHER,"species":"seal"},
            "members":sorted([{"owner":self.a,"scope":self.source["scope"],"subject":UID,"species":"orca","role":"lead"},
                {"owner":third,"scope":"c"*64,"subject":local,"species":"orca","role":"pursue"}],
                key=lambda m:(m["owner"],m["scope"],m["subject"])),"issuedAt":1002,"expiresAt":1022}
        votes={o:cap.signed(decision.COOPERATIVE_DOMAIN,decision.approval_body(plan,o,1,"a"*64,1003),k)
            for o,k in ((self.a,self.ak),(self.b,self.bk),(third,third_key))}
        certificate=decision.plan_event(plan,votes,pins)
        # Real owner and target signatures over fixture snapshot transitions.
        # This checks cryptographic binding; it is not a three-engine run.
        attempts={};decoded={}
        template=self.offer()["body"]
        for m in plan["members"]:
            side=contact.seam(m["owner"],self.b)
            source_pos=[1245,300] if side=="left" else [35,300]
            target_pos=[20,300] if side=="left" else [1260,300]
            b={**template,"version":7,"certificate":certificate,"source":m["owner"],"sourceScope":m["scope"],
                "target":self.b,"targetScope":self.target["scope"],"actor":m["subject"],"victim":OTHER,
                "actorSpecies":"orca","targetSpecies":"seal","purpose":"capture","issuedAt":1004,
                "expiresAt":1004+contact.TTL,"sourcePosition":source_pos,"targetPosition":target_pos,
                "nonce":cap.hash_value(m)}
            b.pop("id")
            b["id"]=cap.hash_value({"domain":"contact-offer-v1",**b})
            d={"version":1,"offer":cap.signed("contact-offer-v1",b,self.bk),
               "at":1005,"strikePower":12.0,"position":source_pos,
               "sourceVital":{"health":90.,"before":80.,"after":75.},
               "transition":{"head":1,"before":"a"*64,"after":"b"*64}}
            key=self.ak if m["owner"]==self.a else third_key
            attempts[m["subject"]]=cap.signed("contact-attempt-v1",d,key)
            decoded[m["subject"]]=contact.read_attempt(attempts[m["subject"]],pins)
        result=decision.actions_event(certificate,attempts,pins)
        self.assertEqual(len(result["remote"]),2)
        self.assertEqual(len({r["shareId"] for r in result["remote"]}),2)
        self.assertEqual(decision.verify_actions_event(result,self.target,pins),plan)
        with self.assertRaises(ValueError): decision.action_bundle(certificate,{UID:attempts[UID]},pins,now=1006)
        with self.assertRaises(ValueError): decision.action_bundle(certificate,attempts,pins,now=1022)
        with self.assertRaises(ValueError): decision.action_bundle(certificate,{UID:attempts[UID],local:attempts[UID]},pins)
        tampered=deepcopy(attempts);tampered[UID]["body"]["strikePower"]=16.0
        with self.assertRaises(ValueError): decision.action_bundle(certificate,tampered,pins)
        self.assertEqual(decision.action_bundle(certificate,attempts,pins,now=1006),result["remote"])
        old=deepcopy(attempts)
        body=old[UID]["body"];body.pop("sourceVital")
        old[UID]=cap.signed("contact-attempt-v1",body,self.ak)
        self.assertEqual(len(decision.action_bundle(certificate,old,pins)),2)
        with self.assertRaisesRegex(ValueError,"native payment"):
            decision.action_bundle(certificate,old,pins,now=1006)
        with self.assertRaisesRegex(ValueError,"aggregate admission"):
            contact.target_candidate(self.load(self.dst)["data"],decoded[UID][0],decoded[UID][1],1006,self.activation)
        with self.assertRaisesRegex(ValueError,"aggregate terminal"):
            contact.read_result({"body":{}},attempts[UID],pins)

    def test_cooperative_certificate_fenced_journal_and_replay(self):
        from services import shared_group_decision as group, shared_v2_capsule as cap
        third_key,third,third_pub=keys.device(self.root/"c")
        pins={**self.pins,third:third_pub}
        store=WorldStore(self.dst)
        try:
            current=store.load()
            enabled=deepcopy(current["data"])
            enabled["life"]["natural_death"]=True
            enabled["ecology"]["lethal_predation"]=True
            store.save(enabled,now=1001,expected_head=current["snapshotId"])
            opening=store.load()
            round_value={"digest":"f"*64,"membershipEpoch":"e"*64,"term":1,
                         "members":sorted(pins)}
            plan={"version":1,"kind":"hunt","round":round_value,"request":"d"*64,
                  "target":{"owner":self.b,"scope":self.target["scope"],"subject":OTHER,"species":"seal"},
                  "members":sorted([{"owner":self.a,"scope":self.source["scope"],"subject":UID,"species":"orca","role":"lead"},
                      {"owner":third,"scope":"c"*64,"subject":"00000000-0000-4000-8000-000000000003",
                       "species":"orca","role":"block"}],key=lambda m:(m["owner"],m["scope"],m["subject"])),
                  "issuedAt":1002,"expiresAt":1022}
            votes={self.b:group.approve_plan(store,self.bk,pins,plan,round_value,1003)}
            # Remote signatures are fixtures; this test is not a three-engine encounter.
            for key,owner in ((self.ak,self.a),(third_key,third)):
                votes[owner]=cap.signed(group.COOPERATIVE_DOMAIN,group.approval_body(plan,owner,1,"a"*64,1003),key)
            with self.assertRaises(ValueError):
                group.prepare_plan(store,plan,{self.b:votes[self.b]},pins,round_value,1004)
            # Verify per-owner network approvals independently before aggregation.
            self.assertEqual(group.read_approval(plan,self.a,votes[self.a],pins,1004)["owner"],self.a)
            with self.assertRaises(ValueError):
                group.read_approval(plan,third,votes[self.a],pins,1004)
            with self.assertRaises(ValueError):
                group.read_approval(plan,self.a,votes[self.a],pins,1022)
            changed_plan=deepcopy(plan);changed_plan["request"]="b"*64
            with self.assertRaises(ValueError):
                group.read_approval(changed_plan,self.a,votes[self.a],pins,1004)
            from unittest.mock import patch
            from services import shared_v2_frame as frame
            request={"kind":group.COOPERATIVE_KIND,"plan":plan,"votes":{o:p for o,p in votes.items() if o!=self.b}}
            self.assertEqual(frame.request_pins(request,self.bk,pins),pins)
            with patch.object(frame,"cooperative_round",return_value=round_value):
                candidate,fresh_event=frame.prepare(store,request,self.bk,pins,REPO,opening["snapshotId"],1004)
            self.assertEqual(candidate,opening["data"])
            self.assertEqual(fresh_event["votes"][self.b]["body"]["approvedAt"],1004)
            self.assertTrue(frame.debit_expired(fresh_event,1022))
            self.assertFalse(frame.debit_expired(fresh_event,1021))
            after,event=group.prepare_plan(store,plan,votes,pins,round_value,1004)
            self.assertEqual(after,opening["data"])
            changed=deepcopy(after);changed["world"]["creatures"][0]["health"]=89.0
            with self.assertRaises(ValueError):
                store.save(changed,now=1004,expected_head=opening["snapshotId"],_v2_event=event)
            store.save(after,now=1004,expected_head=opening["snapshotId"],_v2_event=event)
            self.assertEqual(store.load()["data"],opening["data"])
            self.assertIn(event["id"],[r[0] for r in v2.events(store.db)])
            v2.guard(store.root,store.db)
        finally: store.close()
        store=WorldStore(self.dst)
        try:
            self.assertEqual(group.prepare_plan(store,plan,votes,pins,round_value,1050),(None,event))
            self.assertEqual(v2.existing(store.db,event["id"],group.COOPERATIVE_KIND),event)
            result=group.allocation_preview(plan,101,{UID:3,plan["members"][0]["subject"] if plan["members"][0]["subject"]!=UID else plan["members"][1]["subject"]:1})
            self.assertEqual(sum(r["units"] for r in result["shares"]),101)
            self.assertFalse(result["writes"])
            self.assertEqual(sorted(r["units"] for r in result["shares"]),[25,76])
        finally: store.close()

    def test_cooperative_protocol_is_separate_and_cannot_dispatch_contact(self):
        from unittest.mock import Mock, patch
        from services import shared_contact_link as link
        self.assertIn(link.ALPN_COOPERATIVE,link.SERVER_PROTOCOLS)
        self.assertNotIn(link.ALPN_COOPERATIVE,link.PROTOCOLS)
        sock=Mock();sock.selected_alpn_protocol.return_value=link.ALPN_COOPERATIVE
        ctx=Mock();guard=lambda:True
        local=(self.bk,self.b,self.pins[self.b])
        with patch.object(link.tls,"receive",return_value={"kind":"contact_deliver","nonce":"a"*64,"attempt":{}}):
            with self.assertRaisesRegex(ValueError,"cooperative approval request"):
                link.reply(ctx,sock,local,self.a,self.pins,guard)
        ctx.queue.assert_not_called()
        request={"kind":"cooperative_approval","nonce":"a"*64,"plan":{},"coordinatorVote":{}}
        with patch.object(link.tls,"receive",return_value=request),patch.object(link,"cooperative_approval",return_value={"proof":"fixture"}) as approve,patch.object(link.tls,"send") as send:
            link.reply(ctx,sock,local,self.a,self.pins,guard)
            approve.assert_called_once()
            self.assertEqual(send.call_args.args[1],{"kind":"cooperative_approval_result","nonce":"a"*64,"vote":{"proof":"fixture"}})
        ctx.queue.assert_not_called()

    def test_contact_hit_and_durable_replay_without_migration_or_mass(self):
        opening=[self.load(p)["data"] for p in (self.src,self.dst)]
        offer=self.offer()
        req={"kind":"contact_attempt","offer":offer}
        attempt=self.frame(self.src,self.ak,self.source,req,1002)
        self.assertEqual(self.frame(self.src,self.ak,self.source,req,1003),attempt)
        source=self.load(self.src)["data"]
        self.assertEqual(source["world"]["creatures"][0]["energy"],75.0)
        self.assertEqual(self.load(self.dst)["data"],opening[1])
        req={"kind":"contact_result","attempt":attempt["attempt"]}
        result=self.frame(self.dst,self.bk,self.target,req,1004)
        self.assertEqual(result["result"]["body"]["outcome"],"hit")
        after=self.load(self.dst)
        self.assertEqual(after["data"]["world"]["creatures"][0]["health"],84.0)
        self.assertEqual(self.frame(self.dst,self.bk,self.target,req,1005),result)
        self.assertEqual(self.load(self.dst),after)
        req={"kind":"contact_ack","attempt":attempt["attempt"],"result":result["result"]}
        receipt=self.frame(self.src,self.ak,self.source,req,1006)
        self.assertEqual(self.frame(self.src,self.ak,self.source,req,1007),receipt)
        for i,root in enumerate((self.src,self.dst)):
            final=self.load(root)["data"]
            self.assertEqual(totals(final),totals(opening[i]))
            self.assertEqual(final["balance"],opening[i]["balance"])
            self.assertEqual(final["life"],opening[i]["life"])
            self.assertEqual(final["world"]["creatures"][0]["uuid"],opening[i]["world"]["creatures"][0]["uuid"])
            store=WorldStore(root,readonly=True)
            try:
                v2.guard(root,store.db);v2.events(store.db)
                self.assertEqual(list(contact.unresolved(store.db)),[])
            finally: store.close()

    def test_cold_archive_retains_exact_checkpoint_and_replay(self):
        from unittest.mock import patch
        from services import shared_resource_archive as archive
        offered=self.offer()
        request={"kind":"contact_attempt","offer":offered}
        attempt=self.frame(self.src,self.ak,self.source,request,1002)
        with patch.object(archive,"CONTACT_THRESHOLD",1):
            store=WorldStore(self.src)
            try:
                with store.db:
                    store.db.execute("BEGIN IMMEDIATE")
                    self.assertEqual(archive.compact_contacts(store.db,v2.TABLE),0)
            finally: store.close()
        result=self.frame(self.dst,self.bk,self.target,{"kind":"contact_result","attempt":attempt["attempt"]},1004)
        self.frame(self.src,self.ak,self.source,{"kind":"contact_ack","attempt":attempt["attempt"],"result":result["result"]},1005)
        for root,count in ((self.src,2),(self.dst,1)):
            store=WorldStore(root)
            try:
                before=v2.events(store.db)
                with patch.object(archive,"CONTACT_THRESHOLD",1),store.db:
                    store.db.execute("BEGIN IMMEDIATE")
                    self.assertEqual(archive.compact_contacts(store.db,v2.TABLE),count)
                    self.assertEqual(v2.events(store.db),before)
                    v2.guard(root,store.db)
                self.assertTrue(archive.present(store.db,archive.CONTACT_TABLE))
            finally: store.close()
        self.assertEqual(self.frame(self.src,self.ak,self.source,request,1006),attempt)
        self.assertEqual(self.frame(self.dst,self.bk,self.target,{"kind":"contact_result","attempt":attempt["attempt"]},1006),result)

    def test_expired_and_protected_targets_never_take_damage(self):
        offer=self.offer()
        attempted=self.frame(self.src,self.ak,self.source,{"kind":"contact_attempt","offer":offer},1002)
        before=self.load(self.dst)
        for altered in ("protected","escaped","expired"):
            d=deepcopy(before["data"])
            row=d["world"]["creatures"][0]
            if altered=="protected": row["protected"]=True
            if altered=="escaped": row["pos"]={"$vec2":[640,300]}
            now=1023 if altered=="expired" else 1004
            body=attempted["attempt"]["body"]
            result,outcome=contact.target_candidate(d,body,offer["body"],now,self.activation)
            self.assertEqual(outcome,"miss");self.assertEqual(result,d)
        result=self.frame(self.dst,self.bk,self.target,{"kind":"contact_result","attempt":attempted["attempt"]},1023)
        self.assertEqual(result["result"]["body"]["outcome"],"miss")
        self.assertEqual(self.load(self.dst)["data"],before["data"])

    def test_forged_attempt_and_unrelated_mutation_are_rejected(self):
        offer=self.offer();store=WorldStore(self.src)
        try:
            before=store.load()
            candidate,event=contact.prepare(store,{"kind":"contact_attempt","offer":offer},self.ak,self.pins,REPO,self.source,1002,self.activation)
            changed=deepcopy(candidate);changed["world"]["creatures"][0]["health"]-=1
            with self.assertRaises(ValueError): v2.validate_save(store.db,changed,event)
            self.assertEqual(store.load(),before)
            forged=deepcopy(event["attempt"]);forged["body"]["position"][1]+=1
            with self.assertRaises(ValueError): contact.read_attempt(forged,self.pins)
        finally: store.close()

    def test_contact_audit_and_leave_summary_follow_ack_and_pins(self):
        from services import shared_leave_status as leave
        attempt=self.frame(self.src,self.ak,self.source,
            {"kind":"contact_attempt","offer":self.offer()},1002)
        scope={"worldId":self.source["worldId"]}
        pending=leave.summarize(self.src,scope,self.pins)
        self.assertEqual(pending["contactBreakdown"]["pending"],1)
        self.assertEqual(pending["pendingExports"],0)
        result=self.frame(self.dst,self.bk,self.target,
            {"kind":"contact_result","attempt":attempt["attempt"]},1004)
        ack=self.frame(self.src,self.ak,self.source,
            {"kind":"contact_ack","attempt":attempt["attempt"],"result":result["result"]},1005)
        row=contact.audit_record(ack,self.source,self.pins)
        self.assertEqual((row["actor"],row["victim"],row["outcome"]),(UID,OTHER,"hit"))
        with self.assertRaises(ValueError):
            contact.audit_record(ack,self.source,{self.a:self.pins[self.a]})
        confirmed=leave.summarize(self.src,scope,self.pins)
        self.assertEqual(confirmed["contactBreakdown"],
            {"pending":0,"confirmedHits":1,"confirmedMisses":0,"unverified":0})
        revoked=leave.summarize(self.src,scope,{})
        self.assertEqual(revoked["contactBreakdown"]["unverified"],1)
        self.assertEqual(revoked["contactBreakdown"]["pending"],1)

    def test_extended_species_contract_and_legacy_proof(self):
        offer=self.offer()
        old=contact.read_offer(offer,self.pins)
        self.assertEqual(contact.offer_pair(old),("orca","seal"))
        snap=self.load(self.dst)
        pos=self.load(self.src)["data"]["world"]["creatures"][0]["pos"]["$vec2"]
        extended=contact.make_offer(snap,REPO,self.bk,self.pins,self.target,self.activation,self.a,
            self.source["scope"],UID,"pursuit",pos,"b"*64,1001,actor_species="orca")
        self.assertIsNotNone(extended)
        body=contact.read_offer(extended,self.pins)
        self.assertEqual(body["version"],2)
        self.assertEqual(contact.offer_pair(body),("orca","seal"))
        attempt=self.frame(self.src,self.ak,self.source,{"kind":"contact_attempt","offer":extended},1002)
        result=self.frame(self.dst,self.bk,self.target,{"kind":"contact_result","attempt":attempt["attempt"]},1004)
        self.assertEqual(result["result"]["body"]["outcome"],"hit")
        self.assertEqual(self.load(self.dst)["data"]["world"]["creatures"][0]["health"],84.0)
        self.assertIn("california_sea_lion",contact.targets("pursuit","orca"))
        self.assertNotIn("blue_whale",contact.targets("pursuit","orca"))
        self.assertNotIn("orca",contact.targets("pursuit","shark"))
        with self.assertRaises(ValueError):
            contact.offer_pair({**body,"targetSpecies":"blue_whale"})

    def test_extended_gray_seal_real_store_and_history(self):
        from services import shared_activity
        self.setup_pair("gray_seal")
        pos=self.load(self.src)["data"]["world"]["creatures"][0]["pos"]["$vec2"]
        offered=contact.make_offer(self.load(self.dst),REPO,self.bk,self.pins,self.target,self.activation,self.a,
            self.source["scope"],UID,"pursuit",pos,"c"*64,1001,actor_species="orca")
        self.assertIsNotNone(offered)
        self.assertEqual(contact.offer_pair(contact.read_offer(offered,self.pins)),("orca","gray_seal"))
        attempt=self.frame(self.src,self.ak,self.source,{"kind":"contact_attempt","offer":offered},1002)
        result=self.frame(self.dst,self.bk,self.target,{"kind":"contact_result","attempt":attempt["attempt"]},1004)
        self.assertEqual(result["result"]["body"]["outcome"],"hit")
        self.assertEqual(self.load(self.dst)["data"]["world"]["creatures"][0]["health"],84.0)
        scope={"worldId":self.target["worldId"]}
        rows=shared_activity.page(self.dst,scope,self.pins,contacts=True,contact_species=True)["events"]
        self.assertEqual(rows[0]["contactTargetSpecies"],"gray_seal")
        old=shared_activity.page(self.dst,scope,self.pins,contacts=True)["events"]
        self.assertNotIn("contactTargetSpecies",old[0])

    def test_offline_retirement_preserves_unknown_and_late_ack(self):
        from services import shared_resource_archive as archive, shared_leave_status as leave
        attempt=self.frame(self.src,self.ak,self.source,{"kind":"contact_attempt","offer":self.offer()},1002)
        # Remote actually committed a hit before the network was lost.
        result=self.frame(self.dst,self.bk,self.target,{"kind":"contact_result","attempt":attempt["attempt"]},1004)
        store=WorldStore(self.src)
        try:
            before=v2.events(store.db);data=store.load()["data"]
            with store.db:
                store.db.execute("BEGIN IMMEDIATE")
                self.assertEqual(archive.compact_contacts(store.db,v2.TABLE,now=1005),0)
                self.assertEqual(archive.compact_contacts(store.db,v2.TABLE,now=1100+contact.OFFLINE_RETENTION),1)
                self.assertEqual(v2.events(store.db),before)
                self.assertEqual(list(contact.unresolved(store.db)),[])
                retained,_=contact.cold_page(store.db,self.b)
                self.assertEqual(retained,attempt)
                v2.guard(self.src,store.db)
            self.assertEqual(store.load()["data"],data)
        finally: store.close()
        scope={"worldId":self.source["worldId"]}
        summary=leave.summarize(self.src,scope,self.pins)["contactBreakdown"]
        self.assertEqual(summary["unknownExpired"],1)
        self.assertEqual(summary["pending"],0)
        self.assertEqual(summary["confirmedMisses"],0)
        ack=self.frame(self.src,self.ak,self.source,
            {"kind":"contact_ack","attempt":attempt["attempt"],"result":result["result"]},1200+contact.OFFLINE_RETENTION)
        self.assertEqual(ack["result"],result["result"])
        store=WorldStore(self.src)
        try:
            before=v2.events(store.db)
            with store.db:
                store.db.execute("BEGIN IMMEDIATE")
                self.assertEqual(archive.compact_contacts(store.db,v2.TABLE,now=1300+contact.OFFLINE_RETENTION),1)
                self.assertEqual(v2.events(store.db),before)
                v2.guard(self.src,store.db)
                self.assertIsNone(contact.cold_page(store.db,self.b)[0])
        finally: store.close()
        confirmed=leave.summarize(self.src,scope,self.pins)["contactBreakdown"]
        self.assertEqual(confirmed["confirmedHits"],1)
        self.assertNotIn("unknownExpired",confirmed)

    def test_independent_school_signed_owner_local_hints(self):
        source=deepcopy(self.load(self.src)["data"])
        target=deepcopy(self.load(self.dst)["data"])
        for value,id in ((source,UID),(target,OTHER)):
            row=value["world"]["creatures"][0]
            row["spec"].update(id="atlantic_herring",shape="fish",school=True)
            value["life"]["lineage"][id]["species_id"]="atlantic_herring"
            value["ecology"]["predation_enabled"]=False
        pos=source["world"]["creatures"][0]["pos"]["$vec2"]
        offered=contact.make_offer({"data":target,"snapshotId":1,"headSnapshotId":1,"savedAt":1000,"recovered":False},
            REPO,self.bk,self.pins,self.target,self.activation,self.a,self.source["scope"],UID,
            "school",pos,"d"*64,1001,actor_species="atlantic_herring")
        self.assertIsNotNone(offered)
        b=contact.read_offer(offered,self.pins)
        self.assertEqual(b["version"],3)
        src,p=contact.source_candidate(source,b,1002)
        dst,outcome=contact.target_candidate(target,{"at":1002,"position":p},b,1004,self.activation)
        self.assertEqual(outcome,"hit")
        x=src["world"]["creatures"][0];y=dst["world"]["creatures"][0]
        self.assertEqual(x["sharedSchool"]["direction"],y["sharedSchool"]["direction"])
        self.assertEqual(x["sharedSchool"]["request"],y["sharedSchool"]["request"])
        self.assertNotEqual(x["sharedSchool"]["edge"],y["sharedSchool"]["edge"])
        self.assertEqual(x["energy"],80.0)
        self.assertEqual(y["health"],90.0)
        self.assertEqual(totals(src),totals(source))
        self.assertEqual(totals(dst),totals(target))
        self.assertEqual(contact.target_candidate(target,{"at":1002,"position":p},b,1023,self.activation),(target,"miss"))

    def test_territory_reservation_candidate_is_local_and_bounded(self):
        from services import shared_territory_contact as territory
        value=deepcopy(self.load(self.dst)["data"])
        row=value["world"]["creatures"][0]
        row["spec"].update(id="common_octopus",shape="octopus",scale=0.7)
        row["genome"]["boldness"]=0.1
        row.setdefault("personality",{})["aggression"]=0.1
        row["energy"]=40.0
        value["ecology"]["territory_enabled"]=True
        t=value["territory"]
        t.update(clock=0.0,sites=[{"id":"edge_cave","kind":"cave","pos":row["pos"],"radius":80.0,"owner":OTHER,"source":"","away_since":-1.0}],contests={},cooldowns={},retreats={})
        b={"territorySite":"edge_cave","id":"a"*64,"source":self.a,"target":self.b,"actor":UID,"actorSpecies":"common_octopus","expiresAt":1046,
           "sourceScope":self.source["scope"],"targetScope":self.target["scope"],"victim":OTHER}
        d={"territoryStrength":140.0,"at":1002}
        opening=deepcopy(value)
        after,outcome=territory.resolve(value,row,d,b,1004)
        self.assertEqual(outcome,"hit")
        self.assertEqual(value,opening)
        self.assertEqual(after["territory"]["sites"][0]["owner"],"")
        lease=after["territory"]["sites"][0]["remoteLease"]
        self.assertEqual(lease["subject"],UID)
        self.assertEqual(lease["expiresAt"],1064)
        self.assertEqual(lease["sourceScope"],self.source["scope"])
        self.assertEqual(lease["defender"],OTHER)
        self.assertEqual(after["balance"],value["balance"])
        self.assertEqual(after["life"],value["life"])
        self.assertEqual(territory.resolve(value,row,{**d,"territoryStrength":0},b,1004),(value,"miss"))
        with self.assertRaises(ValueError): territory.validate_change(value,after,None)

    def test_native_capture_admission_never_kills_or_creates_mass(self):
        from services import shared_capture_intent as capture
        value=deepcopy(self.load(self.dst)["data"])
        row=value["world"]["creatures"][0]
        row.update(health=5.0,environment_risk=False,air_risk=False)
        value["life"]["natural_death"]=True
        value["ecology"]["lethal_predation"]=True
        b={"id":"c"*64,"source":self.a,"target":self.b,"actor":UID,"victim":OTHER,
           "actorSpecies":"orca","targetSpecies":"seal","expiresAt":1046,"purpose":"capture"}
        d={"at":1002,"strikePower":12.0,"position":[1245,300] if self.side=="left" else [35,300]}
        opening=deepcopy(value)
        after,outcome=capture.admit(value,row,d,b,1004)
        self.assertEqual(outcome,"hit") # admission only, never terminal death
        self.assertEqual(value,opening)
        self.assertEqual(after["world"]["creatures"][0]["health"],5.0)
        self.assertEqual(after["life"],value["life"])
        self.assertEqual(after["balance"],value["balance"])
        self.assertEqual(after["world"]["creatures"][0]["sharedCapture"]["expiresAt"],1022)
        self.assertEqual(capture.admit(after,after["world"]["creatures"][0],d,b,1005),(after,"miss"))
        with self.assertRaises(ValueError): capture.validate_change(value,after,None)
        capture.validate_change(value,after,{"kind":"contact_result","attempt":{"body":{"offer":{"body":b}}}})

    def test_certified_capture_binds_paid_source_attempt_and_local_roles(self):
        from unittest.mock import patch
        from services import shared_group_decision as group, shared_v2_capsule as cap, shared_capture_intent as capture
        data=deepcopy(self.load(self.dst)["data"])
        target=data["world"]["creatures"][0]
        data["life"]["natural_death"]=True;data["ecology"]["lethal_predation"]=True
        local="00000000-0000-4000-8000-000000000003"
        actor=deepcopy(target);actor.update(uuid=local,health=90.0,energy=80.0,satiety=70.0)
        actor["spec"]["id"]="orca";actor["spec"]["shape"]="orca"
        data["world"]["creatures"].append(actor)
        row=deepcopy(data["life"]["lineage"][OTHER]);row.update(uuid=local,species_id="orca")
        data["life"]["lineage"][local]=row
        b={"id":"d"*64,"purpose":"capture","actor":UID,"victim":OTHER,"source":self.a,
           "sourceScope":self.source["scope"],"target":self.b,"targetScope":self.target["scope"],
           "actorSpecies":"orca","targetSpecies":"seal","expiresAt":1046}
        d={"at":1004,"strikePower":12.0,"position":[1245,300] if self.side=="left" else [35,300]}
        plan={"version":1,"kind":"hunt","round":{"digest":"f"*64,"membershipEpoch":"e"*64,
            "term":1,"members":sorted(self.pins)},"request":b["id"],
            "target":{"owner":self.b,"scope":self.target["scope"],"subject":OTHER,"species":"seal"},
            "members":sorted([{"owner":self.a,"scope":self.source["scope"],"subject":UID,"species":"orca","role":"lead"},
                {"owner":self.b,"scope":self.target["scope"],"subject":local,"species":"orca","role":"pursue"}],
                key=lambda m:(m["owner"],m["scope"],m["subject"])),"issuedAt":1002,"expiresAt":1022}
        votes={}
        for owner,key in ((self.a,self.ak),(self.b,self.bk)):
            votes[owner]=cap.signed(group.COOPERATIVE_DOMAIN,group.approval_body(plan,owner,1,"a"*64,1003),key)
        certificate=group.plan_event(plan,votes,self.pins)
        store=WorldStore(self.dst,readonly=True)
        try:
            # Isolate certificate consumption from the live network transport.
            # Signatures and local enrollment/eligibility are real fixture checks.
            with patch.object(v2,"existing",return_value=certificate):
                binding=group.capture_admission(store.db,data,d,b,self.pins,1005)
                self.assertEqual(binding["localMembers"],[local])
                after,outcome=capture.admit(data,target,d,b,1005,cooperative=binding)
                self.assertEqual(outcome,"hit")
                self.assertEqual(after["world"]["creatures"][0]["sharedCapture"]["cooperative"],binding)
                self.assertEqual(after["world"]["creatures"][0]["sharedCapture"]["expiresAt"],1022)
                self.assertEqual(capture.admit(after,after["world"]["creatures"][0],d,b,1006,cooperative=binding),(after,"miss"))
                with self.assertRaises(ValueError):
                    group.capture_admission(store.db,data,{**d,"at":1002},b,self.pins,1005)
                with self.assertRaises(ValueError):
                    group.capture_admission(store.db,data,d,b,self.pins,1022)
                with self.assertRaises(ValueError):
                    group.capture_admission(store.db,data,d,{**b,"actor":local},self.pins,1005)
                with self.assertRaises(ValueError):
                    group.capture_admission(store.db,after,d,b,self.pins,1006)
        finally: store.close()

    def test_certified_capture_cannot_substitute_native_participants(self):
        from services import shared_capture_intent as capture
        opening=deepcopy(self.load(self.dst)["data"])
        local="00000000-0000-4000-8000-000000000003"
        predator=deepcopy(opening["world"]["creatures"][0])
        predator["uuid"]=local;predator["spec"]["id"]="orca"
        opening["world"]["creatures"].append(predator)
        binding={"certificate":"a"*64,"planDigest":"b"*64,"localMembers":[local],"expiresAt":1020}
        target=opening["world"]["creatures"][0]
        target["sharedCapture"]={"request":"d"*64,"actor":UID,"power":12.0,
            "recipientScope":self.source["scope"],"donorScope":self.target["scope"],
            "donor":self.b,"mealExpiresAt":1120,"cooperative":binding}
        after=deepcopy(opening);after["world"]["creatures"][0].pop("sharedCapture")
        event={"type":"creature.eco.shared_injury","uuid":OTHER,"sharedRequest":"d"*64,
            "sharedActor":UID,"sharedTarget":OTHER,"sharedOutcome":"injured",
            "sharedCooperation":{"members":[local],"teamSize":2,"unguardedDamage":12.0},
            "sharedCertifiedCapture":binding}
        after["life"]["events"].append(event)
        capture.validate_execution(opening,after,None)
        forged=deepcopy(after);forged["life"]["events"][-1].pop("sharedCertifiedCapture")
        with self.assertRaises(ValueError): capture.validate_execution(opening,forged,None)
        forged=deepcopy(after);forged["life"]["events"][-1].pop("sharedCooperation")
        with self.assertRaises(ValueError): capture.validate_execution(opening,forged,None)
        forged=deepcopy(after);forged["life"]["events"][-1]["sharedCertifiedCapture"]["planDigest"]="c"*64
        with self.assertRaises(ValueError): capture.validate_execution(opening,forged,None)

    def test_native_capture_provenance_requires_consumed_intent(self):
        from services import shared_capture_intent as capture
        opening=deepcopy(self.load(self.dst)["data"])
        row=opening["world"]["creatures"][0]
        row["sharedCapture"]={"request":"d"*64,"actor":UID}
        after=deepcopy(opening);after["world"]["creatures"][0].pop("sharedCapture")
        e={"type":"creature.eco.shared_injury","uuid":OTHER,"sharedRequest":"d"*64,
           "sharedActor":UID,"sharedTarget":OTHER,"sharedOutcome":"injured"}
        after["life"]["events"].append(e)
        capture.validate_execution(opening,after,None)
        forged=deepcopy(after);forged["life"]["events"][-1]["sharedRequest"]="e"*64
        with self.assertRaises(ValueError): capture.validate_execution(opening,forged,None)
        with self.assertRaises(ValueError): capture.validate_execution(opening,after,{"kind":"contact_result"})

    def test_capture_meal_exact_particle_direction_and_scope(self):
        from services import shared_capture_meal as meal, shared_detritus_plan as organic
        tag={"version":1,"request":"e"*64,"actor":UID,"victim":OTHER,"recipient":self.a,"recipientScope":self.source["scope"],"donor":self.b,"donorScope":self.target["scope"],"expiresAt":1122.0,"phase":"donor"}
        source_index=1 if self.side=="left" else 0
        particle={"kind":"carcass","amount":3.0,"pos":{"$vec2":[20 if source_index==1 else 1260,300]},"sharedMeal":tag}
        p=organic.particle(particle,0,source_index)
        self.assertEqual(p["arrival"]["sharedMeal"]["phase"],"arrived")
        self.assertEqual(p["before"]["sharedMeal"],tag)
        self.assertEqual(p["arrival"]["amount"],particle["amount"])
        b={"kind":"organic","rows":[p],"source":self.b,"sourceScope":self.target["scope"],"target":self.a,"targetScope":self.source["scope"],"issuedAt":1010}
        self.assertEqual(meal.bind_offer(b),tag)
        with self.assertRaises(ValueError): meal.bind_offer({**b,"targetScope":"0"*64})
        with self.assertRaises(ValueError): meal.bind_offer({**b,"issuedAt":1122})
        with self.assertRaises(ValueError): organic.particle(p["arrival"],0,1-source_index)
        opening=deepcopy(self.load(self.dst)["data"])
        after=deepcopy(opening);after["ecology"]["detritus"].append(particle)
        with self.assertRaises(ValueError): meal.validate_change(opening,after,None)

    def test_foreground_native_closing_binding_and_replay(self):
        from services import shared_v2_frame as frame
        value={"base":8,"requestDigest":"a"*64,"event":{"id":"b"*64,"kind":"contact_attempt",
            "attempt":{"body":{"offer":{"body":{"version":7,"actor":UID}},
            "sourceVital":{"after":75.}}}},"data":{"world":{"creatures":[{"uuid":UID,"energy":75.}]}}}
        proof={"subject":UID,"field":1,"value":75.,"base":8,"requestDigest":"a"*64,"event":"b"*64}
        frame.require_native_closing(value,proof)
        for field,replacement in (("base",9),("requestDigest","c"*64),("event","c"*64),("value",74.),("field",0),("subject",OTHER)):
            with self.assertRaises(ValueError): frame.require_native_closing(value,{**proof,field:replacement})
        with self.assertRaises(ValueError): frame.require_native_closing(value,None)
        value["data"]["world"]["creatures"][0]["energy"]=74.
        with self.assertRaises(ValueError): frame.require_native_closing(value,proof)
        value["data"]=None
        frame.require_native_closing(value,None)
        with self.assertRaises(ValueError): frame.require_native_closing(value,proof)

    def test_exact_remote_apportionment(self):
        from services import shared_capture_intent as capture
        self.assertEqual(capture.exact_apportion(5,{"a":1,"b":1}),{"a":3,"b":2})
        self.assertEqual(capture.exact_apportion(13,{"a":12,"b":14}),{"a":6,"b":7})
        self.assertEqual(capture.exact_apportion(0,{"a":12,"b":14}),{"a":0,"b":0})

    def test_cooperative_aggregate_precommit_checks_every_action_deadline(self):
        from services import shared_v2_frame as frame
        plan={"expiresAt":1020}
        def attempt(at,expires):
            return {"body":{"at":at,"offer":{"body":{"version":7,"expiresAt":expires,
                "certificate":{"plan":plan}}}}}
        event={"kind":"cooperative_actions","plan":plan,
            "actions":{"a":attempt(1005,1012),"b":attempt(1006,1018)}}
        self.assertFalse(frame.debit_expired(event,1011.99))
        self.assertTrue(frame.debit_expired(event,1012))
        self.assertTrue(frame.debit_expired(event,1020))

    def test_capture_meal_precommit_deadline(self):
        from services import shared_detritus_plan as organic, shared_v2_frame as frame
        tag={"version":1,"request":"e"*64,"actor":UID,"victim":OTHER,"recipient":self.a,"recipientScope":self.source["scope"],"donor":self.b,"donorScope":self.target["scope"],"expiresAt":1122.0,"phase":"donor"}
        side=1 if self.side=="left" else 0
        row=organic.particle({"kind":"carcass","amount":3.0,"pos":{"$vec2":[20 if side==1 else 1260,300]},"sharedMeal":tag},0,side)
        offer={"kind":"organic","rows":[row],"source":self.b,"sourceScope":self.target["scope"],"target":self.a,"targetScope":self.source["scope"],"issuedAt":1010,"expiresAt":1130}
        event={"kind":"resource_debit","debit":{"body":{"offer":{"body":offer}}}}
        self.assertFalse(frame.debit_expired(event,1121.9))
        self.assertTrue(frame.debit_expired(event,1122.0))

    def test_group_stable_identity_leader_and_ack(self):
        from services import shared_group as group
        value=deepcopy(self.load(self.src)["data"])
        row=value["world"]["creatures"][0]
        row["genome"]={"boldness":0.5}
        b={"purpose":"group","id":"a"*64,"source":self.a,"sourceScope":self.source["scope"],"target":self.b,
           "targetScope":self.target["scope"],"actor":UID,"victim":OTHER,"actorSpecies":"atlantic_herring","targetRank":200.0,"schoolDirection":1}
        d={"at":1002.0,"sourceRank":group.rank(row)}
        group.propose(value,row,b,1002.0)
        self.assertNotIn("sharedGroup",row)
        target=group.membership(b,d,False)
        self.assertEqual(row["sharedGroupProposal"]["leader"],OTHER)
        self.assertEqual(target["group"],row["sharedGroupProposal"]["group"])
        after=group.acknowledge(value,b,d,{"outcome":"hit"})
        active=after["world"]["creatures"][0]["sharedGroup"]
        self.assertEqual(active["leader"],target["leader"])
        self.assertEqual(active["group"],target["group"])
        self.assertFalse(group.permits(after["world"]["creatures"][0],OTHER,self.b,self.target["scope"],1010))
        self.assertTrue(group.permits(after["world"]["creatures"][0],OTHER,self.b,self.target["scope"],1040))
        self.assertFalse(group.permits(after["world"]["creatures"][0],OTHER,self.b,"0"*64,1040))
        self.assertEqual(group.identity({**b,"id":"b"*64}),active["group"])
        missed=group.acknowledge(value,b,d,{"outcome":"miss"})
        self.assertNotIn("sharedGroup",missed["world"]["creatures"][0])
        with self.assertRaises(ValueError): group.validate_change(value,after,None)

    def test_native_capture_rejects_forged_defender(self):
        from services import shared_capture_intent as capture
        opening=deepcopy(self.load(self.dst)["data"])
        opening["world"]["creatures"][0]["sharedCapture"]={"request":"d"*64,"actor":UID}
        after=deepcopy(opening)
        after["world"]["creatures"][0].pop("sharedCapture")
        e={"type":"creature.eco.shared_injury","uuid":OTHER,"sharedRequest":"d"*64,
           "sharedActor":UID,"sharedTarget":OTHER,"sharedOutcome":"injured",
           "sharedDefense":{"members":["00000000-0000-4000-8000-000000000999"],"unguardedDamage":12.0,"appliedDamage":8.0}}
        after["life"]["events"].append(e)
        with self.assertRaises(ValueError): capture.validate_execution(opening,after,None)
        e["sharedDefense"]["members"]=[OTHER]
        with self.assertRaises(ValueError): capture.validate_execution(opening,after,None)
        e["sharedDefense"]["members"]=["00000000-0000-4000-8000-000000000999"]
        e["sharedDefense"]["appliedDamage"]=0.0
        with self.assertRaises(ValueError): capture.validate_execution(opening,after,None)

    def test_native_cooperation_rejects_remote_or_duplicate_local_hunter(self):
        from services import shared_capture_intent as capture
        opening=deepcopy(self.load(self.dst)["data"])
        opening["world"]["creatures"][0]["sharedCapture"]={"request":"d"*64,"actor":UID,"power":12.0,
            "recipientScope":self.source["scope"],"donorScope":self.target["scope"],"donor":self.b,"mealExpiresAt":1122.0}
        after=deepcopy(opening);after["world"]["creatures"][0].pop("sharedCapture")
        e={"type":"creature.eco.shared_injury","uuid":OTHER,"sharedRequest":"d"*64,
            "sharedActor":UID,"sharedTarget":OTHER,"sharedOutcome":"injured",
            "sharedCooperation":{"members":[UID],"teamSize":2,"unguardedDamage":16.0}}
        after["life"]["events"].append(e)
        with self.assertRaises(ValueError): capture.validate_execution(opening,after,None)
        e["sharedCooperation"]["members"]=[OTHER,OTHER]
        e["sharedCooperation"]["teamSize"]=3
        with self.assertRaises(ValueError): capture.validate_execution(opening,after,None)

    def test_group_multiple_owner_edges_and_expiry(self):
        from services import shared_group as group
        value=deepcopy(self.load(self.src)["data"])
        row=value["world"]["creatures"][0]
        row["genome"]={"boldness":0.5}
        b={"purpose":"group","id":"a"*64,"source":self.a,"sourceScope":self.source["scope"],"target":self.b,
           "targetScope":self.target["scope"],"actor":UID,"victim":OTHER,"actorSpecies":"atlantic_herring","targetRank":200.0,"schoolDirection":1}
        peers=[self.b,"c"*64,"d"*64]
        for i,owner in enumerate(peers):
            peer=OTHER if i==0 else "00000000-0000-4000-8000-00000000099"+str(i)
            offer={**b,"id":str(i+1)*64,"target":owner,"victim":peer}
            now=1002.0+i
            self.assertTrue(group.permits(row,peer,owner,offer["targetScope"],now))
            group.propose(value,row,offer,now)
            d={"at":now,"sourceRank":group.rank(row)}
            value=group.acknowledge(value,offer,d,{"outcome":"hit","at":now+0.1})
            row=value["world"]["creatures"][0]
        self.assertEqual(set(group.live_links(row,1006)),set(peers))
        self.assertFalse(group.compatible_actor(row,"e"*64,None,1006))
        self.assertTrue(group.compatible_actor(row,"e"*64,None,1063))
        self.assertEqual(set(group.live_links(row,1063)),{"d"*64})
        self.assertFalse(group.permits(row,OTHER,self.b,"0"*64,1040))
        after=deepcopy(value)
        after["world"]["creatures"][0]["sharedGroupLinks"][self.b]["peerRank"]=1
        with self.assertRaises(ValueError): group.validate_change(value,after,None)
        after=deepcopy(value)
        after["world"]["creatures"][0]["sharedGroupLinks"].pop(self.b)
        group.validate_change(value,after,None)
