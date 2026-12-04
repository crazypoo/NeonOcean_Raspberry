"""Combined scheduler safety: same peer, separate listeners, single mailbox."""
import tempfile
import unittest
from pathlib import Path
from services import shared_v2_frame as frame, shared_transaction as tx
from services.shared_independent_release import atomic_private
from deployment import shared_combined_delivery as combined


class CombinedDeliveryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.runtime=self.root/"runtime";self.runtime.mkdir(mode=0o700)
        self.resident=self.root/"resident.json";self.resource=self.root/"resource.json"
        self.parent=self.root/"combined.json";self.frame=self.root/"frame.json"
        self.base={"version":2,"network":"192.168.1.0/24","address":"192.168.1.10",
            "peerAddress":"192.168.1.11","port":5001,"peerPort":5001}
        self.resident_cfg={**self.base,"offer":{}}
        self.resource_cfg={**self.base,"port":5002,"peerPort":5002,"resourceOffer":{}}
        atomic_private(self.parent,tx.canonical({"version":2,"residentConfig":str(self.resident),"resourceConfig":str(self.resource)}))
        self.write_configs()

    def write_configs(self):
        atomic_private(self.resident,tx.canonical(self.resident_cfg))
        atomic_private(self.resource,tx.canonical(self.resource_cfg))

    def test_configuration_requires_distinct_ports_and_same_peer(self):
        _,r,x=combined.configurations(self.parent,self.frame)
        self.assertEqual(r[0],self.resident_cfg)
        self.assertEqual(x[0],self.resource_cfg)
        self.resource_cfg["port"]=5001;self.write_configs()
        with self.assertRaises(ValueError): combined.configurations(self.parent,self.frame)
        self.resource_cfg["port"]=5002;self.resource_cfg["peerAddress"]="192.168.1.12";self.write_configs()
        with self.assertRaises(ValueError): combined.configurations(self.parent,self.frame)

    def test_mailbox_owns_lane_until_engine_removes_request(self):
        active={0:object(),1:object()}
        self.assertEqual(combined.choose_lane(self.runtime,active,0),0)
        self.assertEqual(combined.choose_lane(self.runtime,active,1),1)
        request=self.runtime/"v2-frame-request.json"
        self.assertTrue(frame.enqueue(self.runtime,{"kind":"resource_debit","offer":{}}))
        self.assertEqual(combined.choose_lane(self.runtime,active,0),1)
        self.assertIsNone(combined.choose_lane(self.runtime,{0:object()},0))
        self.assertFalse(frame.enqueue(self.runtime,{"kind":"export","offer":{}}))
        request.unlink()
        self.assertTrue(frame.enqueue(self.runtime,{"kind":"export","offer":{}}))
        self.assertEqual(combined.choose_lane(self.runtime,active,1),0)
        request.unlink()
        self.assertTrue(frame.enqueue(self.runtime,{"kind":"unknown"}))
        self.assertIsNone(combined.choose_lane(self.runtime,active,0))


    def test_group_configuration_and_exact_peer_mailbox_routing(self):
        from services import shared_tls as tls, shared_identity as keys
        from services import shared_v2_store as v2, shared_contract as wire
        from types import SimpleNamespace
        key,owner,pub=keys.device(self.root/"owner")
        _,a,ap=keys.device(self.root/"a")
        _,b,bp=keys.device(self.root/"b")
        certs=[tls.certificate(self.root/peer)[3].read_text() for peer in ("a","b")]
        fc={"version":2,"confirmation":v2.CONFIRM,"identityRoot":str(self.root/"owner"),
            "worldRoot":str(self.root/"world"),"peerCertificates":certs}
        atomic_private(self.frame,tx.canonical(fc))
        group={"version":2,"lanes":[{"peer":a,"kind":"resident","config":str(self.resident)},
            {"peer":b,"kind":"resource","config":str(self.resource)}]}
        atomic_private(self.parent,tx.canonical(group))
        self.resource_cfg["peerAddress"]="192.168.1.12"
        self.write_configs()
        all_pins={owner:pub,a:ap,b:bp}
        _,lanes=combined.group_configurations(self.parent,self.frame,fc,all_pins)
        self.assertEqual(lanes[0][-1],{owner:pub,a:ap})
        self.assertEqual(lanes[1][-1],{owner:pub,b:bp})
        offer_a={"body":{"source":owner,"target":a,"id":"a"*64}}
        offer_b={"body":{"source":owner,"target":b,"id":"b"*64}}
        request={"kind":"resource_debit","offer":offer_b}
        self.assertEqual(frame.bilateral_pins(request,key,all_pins),{owner:pub,b:bp})
        with self.assertRaises(ValueError): frame.bilateral_pins(request,key,{owner:pub,a:ap})
        active={0:(SimpleNamespace(offered=offer_a),),1:(SimpleNamespace(offered=offer_b),)}
        self.assertTrue(frame.enqueue(self.runtime,request))
        self.assertEqual(combined.request_lane(self.runtime,owner,lanes,active,0),1)
        self.assertIsNone(combined.request_lane(self.runtime,owner,lanes,{0:active[0]},0))
        self.assertIsNone(combined.request_lane(self.runtime,owner,lanes,{1:(SimpleNamespace(offered=offer_a),)},0))
        (self.runtime/"v2-frame-request.json").unlink()
        self.assertEqual(combined.request_lane(self.runtime,owner,lanes,active,0),0)
        self.assertEqual(combined.request_lane(self.runtime,owner,lanes,active,1),1)
        group["lanes"][1]["peer"]="c"*64
        atomic_private(self.parent,tx.canonical(group))
        with self.assertRaises(ValueError): combined.group_configurations(self.parent,self.frame,fc,all_pins)


    def test_revoking_one_peer_preserves_other_bilateral_authority(self):
        from services import shared_tls as tls, shared_identity as keys
        from services import shared_v2_store as v2
        _,a,_=keys.device(self.root/"a")
        _,b,_=keys.device(self.root/"b")
        ap,bp=[tls.certificate(self.root/peer)[3].read_text() for peer in ("a","b")]
        cfg={"version":2,"confirmation":v2.CONFIRM,"identityRoot":str(self.root/"owner"),
            "worldRoot":str(self.root/"world"),"peerCertificates":[ap,bp]}
        atomic_private(self.frame,tx.canonical(cfg))
        policy=self.root/"policy.json"
        raw={"enabled":True,"address":"192.168.1.10","network":"192.168.1.0/24","port":5000,"certificates":[ap,bp]}
        env={"NEONOCEAN_SHARED_POLICY":str(policy)}
        atomic_private(policy,tx.canonical(raw))
        self.assertTrue(frame.policy_allowed(self.frame,env,peer=a))
        self.assertTrue(frame.policy_allowed(self.frame,env,peer=b))
        raw["certificates"]=[bp]
        atomic_private(policy,tx.canonical(raw))
        self.assertTrue(frame.policy_allowed(self.frame,env))
        self.assertFalse(frame.policy_allowed(self.frame,env,peer=a))
        self.assertTrue(frame.policy_allowed(self.frame,env,peer=b))
        raw["enabled"]=False
        atomic_private(policy,tx.canonical(raw))
        self.assertFalse(frame.policy_allowed(self.frame,env))


    def test_authenticated_address_leases_are_private_and_revision_bound(self):
        import ipaddress
        from services import shared_status
        peer="a"*64;scope={"worldId":"legacy","worldEpoch":3}
        net=ipaddress.IPv4Network("192.168.1.0/24")
        base={"members":1,"state":"observation_only","ecologyWrites":False,"controlRevision":2,
              "authenticatedEndpoints":{peer:{"address":"192.168.1.20","remainingMs":4000}}}
        shared_status.publish(self.runtime,scope,base,now=1000)
        self.assertEqual(shared_status.authenticated_addresses(self.runtime,scope,2,net,now=1001),{peer:"192.168.1.20"})
        self.assertNotIn("authenticatedEndpoints",shared_status.summary(base))
        self.assertEqual(shared_status.authenticated_addresses(self.runtime,scope,2,net,now=1004),{})
        with self.assertRaises(ValueError): shared_status.authenticated_addresses(self.runtime,scope,3,net,now=1001)
        with self.assertRaises(ValueError): shared_status.authenticated_addresses(self.runtime,{**scope,"worldEpoch":4},2,net,now=1001)
        changed={**base,"authenticatedEndpoints":{peer:{"address":"192.168.1.21","remainingMs":4000}}}
        shared_status.publish(self.runtime,scope,changed,now=1002)
        self.assertEqual(shared_status.authenticated_addresses(self.runtime,scope,2,net,now=1003),{peer:"192.168.1.21"})
        invalid={**base,"authenticatedEndpoints":{peer:{"address":"8.8.8.8","remainingMs":4000}}}
        shared_status.publish(self.runtime,scope,invalid,now=1002)
        with self.assertRaises(ValueError): shared_status.authenticated_addresses(self.runtime,scope,2,net,now=1003)


    def test_automatic_debit_checks_current_local_and_remote_roster(self):
        from services import shared_contract as wire, shared_tls as tls, shared_status
        _,owner,_,_,_=tls.certificate(self.root/"donor")
        _,target,_,certificate,_=tls.certificate(self.root/"receiver")
        _,extra,_,third,_=tls.certificate(self.root/"third")
        digest=wire.roster_digest([owner,target])
        policy=self.root/"policy.json"
        p={"enabled":True,"address":"192.168.1.10","network":"192.168.1.0/24",
           "port":5000,"certificates":[certificate.read_text()]}
        atomic_private(policy,tx.canonical(p))
        lane={**self.base,"peerAddress":None,"discoverOfferPath":str(self.root/"offer"),
              "fetchTargetSnapshot":True,"publishSourceSnapshot":True,"cycleOffers":True}
        atomic_private(self.resident,tx.canonical(lane))
        group={"version":3,"dynamicPeerAddresses":True,"topologyRoster":digest,
               "lanes":[{"peer":target,"kind":"resident","direction":"source","config":str(self.resident)}]}
        atomic_private(self.parent,tx.canonical(group))
        env={"NEONOCEAN_SHARED_POLICY":str(policy),"NEONOCEAN_SHARED_V2_DELIVERY_CONFIG":str(self.parent)}
        scope={"worldId":"legacy","worldEpoch":3}
        offered={"body":{"source":owner,"target":target}}
        def eligible():
            return frame.dynamic_peer_available(self.runtime,offered,scope,2,"resident",env=env)
        base={"members":1,"ecologyWrites":False,"controlRevision":2,"epoch":"d"*64,"revision":1,
              "authenticatedEndpoints":{target:{"address":"192.168.1.11","remainingMs":5000}}}
        shared_status.publish(self.runtime,scope,base)
        self.assertFalse(eligible())
        shared_status.publish(self.runtime,scope,{**base,"authenticatedRosters":{target:wire.roster_digest([owner,target,extra])}})
        self.assertFalse(eligible())
        matching={**base,"authenticatedRosters":{target:digest}}
        shared_status.publish(self.runtime,scope,matching)
        self.assertFalse(eligible()) # old roster-only observation cannot authorize new debit
        shared_status.publish(self.runtime,scope,{**matching,"authenticatedTopologyViews":{
            target:{"members":[target],"remainingMs":4000}}})
        self.assertFalse(eligible())
        shared_status.publish(self.runtime,scope,{**matching,"authenticatedTopologyViews":{
            target:{"members":sorted([owner,target]),"remainingMs":4000}}})
        self.assertTrue(eligible())
        mesh=wire.mesh_digest(digest)
        atomic_private(self.parent,tx.canonical({**group,"topologyMesh":mesh}))
        self.assertFalse(eligible())  # roster/view-only peer is not V4-ready
        views={target:{"members":sorted([owner,target]),"remainingMs":4000}}
        packet={**matching,"authenticatedTopologyViews":views,"localMeshGeneration":mesh}
        shared_status.publish(self.runtime,scope,{**packet,"authenticatedMeshGenerations":{target:"f"*64}})
        self.assertFalse(eligible())
        shared_status.publish(self.runtime,scope,{**packet,"authenticatedMeshGenerations":{target:mesh}})
        self.assertFalse(eligible())  # digest alone is not a complete mesh
        import ipaddress
        from deployment import shared_provision
        trust=tls.Trust(p["certificates"])
        plan=shared_provision.plan(shared_provision.automatic_manifest(owner,trust),p,
            ipaddress.IPv4Network(p["network"]),owner,trust,self.root/"cache")
        rows=[]
        for index,(peer,resident,resources) in enumerate(plan):
            for kind,cfg in (("resident",resident),("resource",resources)):
                path=self.root/("mesh-%d-%s.json"%(index,kind))
                atomic_private(path,tx.canonical(cfg))
                rows.append({"peer":peer,"kind":kind,"direction":combined.lane_direction(cfg,kind),"config":str(path)})
        mesh_group={**group,"topologyMesh":mesh,"lanes":rows}
        atomic_private(self.parent,tx.canonical(mesh_group))
        self.assertFalse(eligible()) # legacy mesh has no confirmed component round
        def confirmed(packet,peer_epoch="a"*64,peer_revision=1,term=1):
            generations={owner:{"epoch":packet["epoch"],"revision":packet["revision"]},
                         target:{"epoch":peer_epoch,"revision":peer_revision}}
            from services.shared_membership import genesis
            epoch=genesis([owner,target])
            agreed=wire.topology_round(digest,mesh,generations,membership_epoch=epoch)
            vote={"digest":agreed["digest"],"term":term,"voteDigest":agreed["digest"],"membershipEpoch":epoch}
            return {**packet,"localDurableRound":{**generations[owner],**vote},
                    "authenticatedTopologyRounds":{target:{
                "epoch":peer_epoch,"revision":peer_revision,**vote,"remainingMs":4000}}}
        good=confirmed({**packet,"authenticatedMeshGenerations":{target:mesh}})
        shared_status.publish(self.runtime,scope,{k:v for k,v in good.items() if k!="localDurableRound"})
        self.assertFalse(eligible()) # peer echoes cannot substitute for local retained acknowledgement
        shared_status.publish(self.runtime,scope,good)
        self.assertTrue(eligible())
        mismatch={**good,"authenticatedTopologyRounds":{target:{**good["authenticatedTopologyRounds"][target],"membershipEpoch":"f"*64}}}
        shared_status.publish(self.runtime,scope,mismatch)
        self.assertFalse(eligible())
        shared_status.publish(self.runtime,scope,good)
        self.assertEqual(len(combined.validate_mesh_lanes(mesh_group,owner,trust.pins,self.parent,policy=p)),4)
        def authority():
            return frame.dynamic_peer_admission(self.runtime,offered,scope,2,"resident",env=env)
        ok,fence=authority()
        self.assertTrue(ok);self.assertTrue(wire.hex64(fence))
        shared_status.publish(self.runtime,scope,good)
        self.assertEqual(authority(),(True,fence))
        shared_status.publish(self.runtime,scope,{**good,"revision":2})
        self.assertEqual(authority(),(False,None)) # old peer echo
        shared_status.publish(self.runtime,scope,confirmed({**good,"revision":2}))
        self.assertTrue(authority()[0]);self.assertNotEqual(authority()[1],fence)
        shared_status.publish(self.runtime,scope,confirmed({**good,"epoch":"e"*64}))
        self.assertTrue(authority()[0]);self.assertNotEqual(authority()[1],fence)
        shared_status.publish(self.runtime,scope,confirmed(good,peer_epoch="b"*64))
        self.assertTrue(authority()[0]);self.assertNotEqual(authority()[1],fence)
        shared_status.publish(self.runtime,scope,{**good,"revision":True})
        self.assertEqual(authority(),(False,None))
        shared_status.publish(self.runtime,scope,good)
        self.assertEqual(authority(),(True,fence))
        from services import shared_term_journal as journal
        root=self.root/"term-owner";root.mkdir(mode=0o700)
        def actual():
            return frame.dynamic_peer_admission(self.runtime,offered,scope,2,"resident",env=env,identity_root=root)
        self.assertEqual(actual(),(False,None))
        gen={owner:{"epoch":good["epoch"],"revision":good["revision"]},
             target:{"epoch":"a"*64,"revision":1}}
        first=journal.vote(root,owner,{owner,target},mesh,gen,1)
        self.assertEqual(actual(),(False,None)) # a vote is not an authority hold
        from unittest.mock import patch
        boot="11111111-1111-1111-1111-111111111111"
        with patch.object(journal,"boot_id",return_value=boot),patch.object(journal.time,"monotonic_ns",return_value=100*10**9):
            journal.grant(root,owner,{owner,target},first)
            self.assertEqual(actual(),(False,None)) # full cohort not activated
            peer_report={k:v for k,v in good["authenticatedTopologyRounds"][target].items() if k!="remainingMs"}
            journal.activate_cohort(root,owner,{owner,target},first,{target:peer_report})
            self.assertEqual(actual(),(True,fence))
            with self.assertRaises(ValueError): journal.vote(root,owner,{owner,target},mesh,gen,2)
        with patch.object(journal,"boot_id",return_value=boot),patch.object(journal.time,"monotonic_ns",return_value=125*10**9):
            second=journal.vote(root,owner,{owner,target},mesh,gen,2)
            journal.grant(root,owner,{owner,target},second)
        with patch.object(journal,"boot_id",return_value=boot),patch.object(journal.time,"monotonic_ns",return_value=125*10**9):
            self.assertEqual(actual(),(False,None))
            shared_status.publish(self.runtime,scope,confirmed(good,term=2))
            self.assertTrue(actual()[0])
        self.assertTrue(authority()[0]);self.assertNotEqual(authority()[1],fence)
        mixed={**good,"authenticatedTopologyRounds":{target:{**good["authenticatedTopologyRounds"][target],"term":2}}}
        shared_status.publish(self.runtime,scope,mixed)
        self.assertFalse(eligible())
        shared_status.publish(self.runtime,scope,good)
        for row in rows:
            path=Path(row["config"]); original=frame.read_private(path,32768)
            bad={**original,"peerPort":original["peerPort"]+40}
            atomic_private(path,tx.canonical(bad))
            self.assertFalse(eligible())  # even a different lane invalidates this generation
            atomic_private(path,tx.canonical(original))
        self.assertTrue(eligible())
        atomic_private(self.parent,tx.canonical({**mesh_group,"lanes":rows[:-1]}))
        self.assertFalse(eligible())
        atomic_private(self.parent,tx.canonical(mesh_group))
        self.assertTrue(eligible())
        shared_status.publish(self.runtime,scope,{**packet,"localMeshGeneration":"f"*64,"authenticatedMeshGenerations":{target:mesh}})
        self.assertFalse(eligible())
        atomic_private(policy,tx.canonical({**p,"certificates":[certificate.read_text(),third.read_text()]}))
        self.assertFalse(eligible())
        # The roster gate is a new-debit gate, not an imported-credit gate.
        self.assertTrue(frame.managed_export_allowed(self.runtime,{"kind":"import"},scope,2,{}))

    def test_mesh_minority_cannot_admit_even_with_matching_round(self):
        import ipaddress
        from services import shared_contract as w, shared_status as status
        a,b,c,d,e=[ch*64 for ch in "abcde"];approved={a,b,c,d,e}
        roster=w.roster_digest(approved);mesh=w.mesh_digest(roster)
        scope={"worldId":"legacy","worldEpoch":3};net=ipaddress.IPv4Network("192.168.1.0/24")
        def packet(members):
            gen={m:{"epoch":m,"revision":1} for m in members}
            from services.shared_membership import genesis
            epoch=genesis(sorted(approved))
            round_=w.topology_round(roster,mesh,gen,membership_epoch=epoch)
            vote={"digest":round_["digest"],"term":1,"voteDigest":round_["digest"],"membershipEpoch":epoch}
            peers=set(members)-{a}
            return {"members":len(peers),"ecologyWrites":False,"controlRevision":2,**gen[a],
                    "localMeshGeneration":mesh,"localDurableRound":{**gen[a],**vote},
                    "authenticatedEndpoints":{m:{"address":"192.168.1."+str(10+i),"remainingMs":5000} for i,m in enumerate(sorted(peers))},
                    "authenticatedRosters":{m:roster for m in peers},
                    "authenticatedMeshGenerations":{m:mesh for m in peers},
                    "authenticatedTopologyViews":{m:{"members":sorted(members),"remainingMs":4000} for m in peers},
                    "authenticatedTopologyRounds":{m:{**gen[m],**vote,"remainingMs":4000} for m in peers}}
        status.publish(self.runtime,scope,packet([a,b]),now=1000)
        self.assertEqual(status.active_group_addresses(self.runtime,scope,2,net,a,approved-{a},1001,mesh=mesh),{})
        status.publish(self.runtime,scope,packet([a,b,c]),now=1000)
        self.assertEqual(set(status.active_group_addresses(self.runtime,scope,2,net,a,approved-{a},1001,mesh=mesh)),{b,c})

    def test_monotonic_mailbox_age_cannot_be_extended_by_wall_clock(self):
        import time
        from services import shared_status as status
        scope={"worldId":"legacy","worldEpoch":3}
        peer="a"*64
        packet={"authenticatedEndpoints":{peer:{"address":"192.168.1.11","remainingMs":1000}}}
        sample=time.monotonic()
        status.publish(self.runtime,scope,packet,now=1000,sampled_monotonic=sample)
        self.assertIn(peer,status.load(self.runtime,scope,now=1000,monotonic_now=sample+.5)["authenticatedEndpoints"])
        self.assertNotIn(peer,status.load(self.runtime,scope,now=1000,monotonic_now=sample+1.1)["authenticatedEndpoints"])
        with self.assertRaises(ValueError): status.load(self.runtime,scope,now=1000,monotonic_now=sample+7)
        with self.assertRaises(ValueError): status.load(self.runtime,scope,now=1000,monotonic_now=sample-.1)

    def test_bootstrap_rotation_does_not_prefer_first_pair_forever(self):
        from deployment.shared_combined_delivery import bootstrap_order
        self.assertEqual(bootstrap_order(0,0),[])
        self.assertEqual(bootstrap_order(16,14),[14,15,*range(14)])
        cursor=0;selected=[]
        for _ in range(4):
            chosen=bootstrap_order(16,cursor)[:4]
            selected.extend(chosen);cursor=(chosen[-1]+1)%16
        self.assertEqual(selected,list(range(16)))

    def test_live_component_requires_every_observed_peer_to_agree_and_expires(self):
        import ipaddress
        from services import shared_status as status,shared_contract as wire
        owner,a,b="a"*64,"b"*64,"c"*64
        roster=wire.roster_digest([owner,a,b])
        scope={"worldId":"legacy","worldEpoch":3}
        net=ipaddress.IPv4Network("192.168.1.0/24")
        addresses={a:"192.168.1.20",b:"192.168.1.21"}
        base={"members":2,"ecologyWrites":False,"controlRevision":2,
              "authenticatedEndpoints":{p:{"address":address,"remainingMs":5000} for p,address in addresses.items()},
              "authenticatedRosters":{p:roster for p in addresses},
              "authenticatedTopologyViews":{p:{"members":[owner,a,b],"remainingMs":3000} for p in addresses}}
        def check(packet,expected,now=1001):
            status.publish(self.runtime,scope,packet,now=1000)
            self.assertEqual(status.active_group_addresses(self.runtime,scope,2,net,owner,{a,b},now),expected)
        check(base,addresses)
        # In the full group A can debit to B, never jump directly to C.
        self.assertEqual(status.active_neighbor_addresses(self.runtime,scope,2,net,owner,{a,b},1001),
                         {a:addresses[a]})
        check(base,{},1003)
        check({**base,"authenticatedTopologyViews":{a:base["authenticatedTopologyViews"][a]}},{})
        check({**base,"authenticatedTopologyViews":{**base["authenticatedTopologyViews"],
            b:{"members":[a,b],"remainingMs":3000}}},{})
        # A partition may settle into a smaller component, but an old
        # three-member assertion cannot authorize a new two-member debit.
        smaller={**base,"members":1,"authenticatedEndpoints":{a:base["authenticatedEndpoints"][a]},
                 "authenticatedRosters":{a:roster},"authenticatedTopologyViews":{a:base["authenticatedTopologyViews"][a]}}
        check(smaller,{})
        smaller["authenticatedTopologyViews"]={a:{"members":[owner,a],"remainingMs":3000}}
        check(smaller,{a:addresses[a]})
        # If the middle device disappears, the retained A-C pair becomes
        # the facing seam only after both views converge to that component.
        bypass={**base,"members":1,"authenticatedEndpoints":{b:base["authenticatedEndpoints"][b]},
                "authenticatedRosters":{b:roster},
                "authenticatedTopologyViews":{b:{"members":[owner,b],"remainingMs":3000}}}
        check(bypass,{b:addresses[b]})
        self.assertEqual(status.active_neighbor_addresses(self.runtime,scope,2,net,owner,{a,b},1001),
                         {b:addresses[b]})
        bypass["authenticatedTopologyViews"][b]["members"]=[owner,a,b]
        check(bypass,{})
        self.assertEqual(status.active_neighbor_addresses(self.runtime,scope,2,net,owner,{a,b},1001),{})
        self.assertNotIn("authenticatedTopologyViews",status.summary(base))
        bad={**base,"authenticatedTopologyViews":{a:{"members":[owner,a],"remainingMs":5001}}}
        with self.assertRaises(ValueError): check(bad,{})

    def test_roster_status_is_redacted_and_expires_with_endpoints(self):
        from services import shared_status as status
        a,b,c=["a"*64,"b"*64,"c"*64]
        local="d"*64
        scope={"worldId":"legacy","worldEpoch":3}
        base={"members":3,"ecologyWrites":False,"controlRevision":2,
              "localRoster":{"digest":local,"approved":4},
              "authenticatedEndpoints":{p:{"address":"192.168.1."+str(i+10),"remainingMs":r}
                  for i,(p,r) in enumerate(((a,1000),(b,4000),(c,5000)))},
              "authenticatedRosters":{a:local,b:"e"*64}}
        status.publish(self.runtime,scope,base,now=1000)
        result=status.query(self.runtime,scope,now=1000,control_revision=2)
        self.assertEqual(result["rosterStatus"],{"approved":4,"compatibleOnline":3,
            "matching":1,"different":1,"legacy":1})
        self.assertFalse(result["ecologyWrites"])
        for private in ("localRoster","authenticatedEndpoints","authenticatedRosters"):
            self.assertNotIn(private,result)
        self.assertEqual(status.query(self.runtime,scope,now=1002,control_revision=2)["rosterStatus"],
            {"approved":4,"compatibleOnline":2,"matching":0,"different":1,"legacy":1})
        self.assertEqual(status.query(self.runtime,scope,now=1005,control_revision=2)["rosterStatus"],
            {"approved":4,"compatibleOnline":0,"matching":0,"different":0,"legacy":0})

    def test_matching_roster_is_required_only_for_roster_bound_addresses(self):
        import ipaddress
        from services import shared_status, shared_contract as wire
        peer="a"*64;owner="b"*64
        scope={"worldId":"legacy","worldEpoch":3}
        net=ipaddress.IPv4Network("192.168.1.0/24")
        digest=wire.roster_digest([peer,owner])
        other=wire.roster_digest([peer,owner,"c"*64])
        base={"members":1,"ecologyWrites":False,"controlRevision":2,
              "authenticatedEndpoints":{peer:{"address":"192.168.1.20","remainingMs":4000}}}
        def addresses(roster=None,now=1001):
            return shared_status.authenticated_addresses(self.runtime,scope,2,net,now=now,roster=roster)
        shared_status.publish(self.runtime,scope,base,now=1000)
        self.assertEqual(addresses(),{peer:"192.168.1.20"})
        self.assertEqual(addresses(digest),{})
        mismatch={**base,"authenticatedRosters":{peer:other}}
        shared_status.publish(self.runtime,scope,mismatch,now=1000)
        self.assertEqual(addresses(digest),{})
        self.assertEqual(addresses(),{peer:"192.168.1.20"})
        matching={**base,"authenticatedRosters":{peer:digest}}
        shared_status.publish(self.runtime,scope,matching,now=1000)
        self.assertEqual(addresses(digest),{peer:"192.168.1.20"})
        self.assertEqual(addresses(digest,1004),{})
        self.assertNotIn("authenticatedRosters",shared_status.summary(matching))
        invalid={**base,"authenticatedRosters":{"f"*64:digest}}
        shared_status.publish(self.runtime,scope,invalid,now=1000)
        with self.assertRaises(ValueError): addresses(digest)

    def test_ecology_cycle_requires_live_repeating_seam_and_no_exclusive_purpose(self):
        from deployment import shared_v2_delivery as delivery
        self.resident_cfg={**self.base,"selectedBundlePath":str(self.root/"bundle"),
                           "fetchSourceSnapshot":True,"publishTargetSnapshot":True,
                           "entrySide":"left","ecologyCycle":True}
        self.write_configs()
        cfg,_=delivery.config(self.resident)
        self.assertTrue(cfg["cycleOffers"])
        self.assertTrue(cfg["ecologyCycle"])
        original=self.resident_cfg.copy()
        for change in ({"pursuitOnly":True},{"breedingOnly":True},{"cycleOffers":False},
                       {"entrySide":None},{"ecologyCycle":"true"}):
            self.resident_cfg={**original,**change}
            self.write_configs()
            with self.assertRaises(ValueError): delivery.config(self.resident)
