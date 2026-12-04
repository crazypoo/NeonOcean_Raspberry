import ipaddress
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from deployment import shared_provision as provision, shared_v2_delivery as delivery
from services.shared_transaction import canonical


class SharedProvisionTests(unittest.TestCase):
    def test_three_peers_agree_on_adjacent_lanes(self):
        ids=[x*64 for x in "abc"]
        members=[{"peer":peer,"address":"192.168.1."+str(i+10)} for i,peer in enumerate(ids)]
        manifest={"version":1,"basePort":5100,"members":members}
        net=ipaddress.IPv4Network("192.168.1.0/24")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            plans=[]
            for i,owner in enumerate(ids):
                trust=SimpleNamespace(pins={p:None for p in ids if p!=owner})
                policy={"address":members[i]["address"],"port":5000}
                lanes=provision.plan(manifest,policy,net,owner,trust,root/owner)
                plans.append({p:(r,x) for p,r,x in lanes})
                for peer,r,x in lanes:
                    for kind,cfg in (("resident",r),("resource",x)):
                        file=root/(owner+peer+kind)
                        provision.immutable(file,cfg,8192)
                        validated,_=delivery.config(file)
                        self.assertEqual(validated,cfg)
            self.assertEqual(len(plans[0]),1)
            self.assertEqual(len(plans[1]),2)
            self.assertEqual(len(plans[2]),1)
            for i in range(2):
                lres,lstock=plans[i][ids[i+1]]
                rres,rstock=plans[i+1][ids[i]]
                self.assertEqual(lres["port"],rres["port"])
                self.assertEqual(lstock["port"],rstock["port"])
                self.assertIn("discoverOfferPath",lres)
                self.assertTrue(rres["ecologyCycle"])
                self.assertIn("resourceAutoTargetPath",lstock)
                self.assertIn("resourceDiscoverPath",rstock)
                self.assertEqual(lstock["resourceSourceIndex"],rstock["resourceSourceIndex"])
            self.assertNotEqual(plans[1][ids[0]][0]["port"],plans[1][ids[2]][0]["port"])
            marker=root/"binding.json"
            provision.immutable(marker,manifest)
            provision.immutable(marker,manifest)
            with self.assertRaises(ValueError): provision.immutable(marker,{**manifest,"basePort":5200})
            self.assertEqual(marker.read_bytes(),canonical(manifest))
            trust=SimpleNamespace(pins={ids[1]:None,ids[2]:None})
            policy={"address":members[0]["address"],"port":5000}
            for bad in ({**manifest,"basePort":5000},{**manifest,"members":members[:2]},
                        {**manifest,"members":[members[0],members[1],members[1]]}):
                with self.assertRaises(ValueError): provision.plan(bad,policy,net,ids[0],trust,root)
    def test_no_implicit_authority_or_unconfigured_activation(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={"NEONOCEAN_SHARED_TOPOLOGY":str(Path(tmp)/"roster")}
            self.assertFalse(provision.configure(env,tmp,tmp,None))
            self.assertNotIn("NEONOCEAN_SHARED_V2_FRAME_CONFIG",env)
            env["NEONOCEAN_SHARED_OBSERVATION"]="0"
            self.assertFalse(provision.configure(env,tmp,tmp,{"kind":"resident_escrow_v2"}))


    def test_bidirectional_roster_generates_four_exact_lanes_per_neighbor(self):
        from deployment import shared_combined_delivery as combined
        from services import shared_identity as keys, shared_tls as tls, shared_v2_store as v2
        from services.shared_independent_release import atomic_private
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            local=[keys.device(root/str(i)) for i in range(3)]
            ids=[item[1] for item in local]
            members=[{"peer":peer,"address":"192.168.1."+str(i+10)} for i,peer in enumerate(ids)]
            manifest={"version":2,"basePort":5100,"members":members}
            net=ipaddress.IPv4Network("192.168.1.0/24")
            all_plans=[]
            for i,owner in enumerate(ids):
                others=[j for j in range(3) if j!=i]
                certs=[tls.certificate(root/str(j))[3].read_text() for j in others]
                trust=tls.Trust(certs)
                policy={"address":members[i]["address"],"port":5000}
                configs=provision.plan(manifest,policy,net,owner,trust,root/owner)
                rows=[];pins={owner:local[i][2]};pems=[];planned={}
                for peer,r,x in configs:
                    if peer not in pins:
                        pins[peer]=bytes.fromhex(trust.pins[peer]);pems.append(trust.certificates[peer][1])
                    for kind,cfg in (("resident",r),("resource",x)):
                        direction=combined.lane_direction(cfg,kind)
                        path=root/(owner+peer+kind+direction)
                        provision.immutable(path,cfg)
                        rows.append({"peer":peer,"kind":kind,"direction":direction,"config":str(path)})
                        planned[(peer,kind,direction)]=cfg
                fc={"version":2,"confirmation":v2.CONFIRM,"identityRoot":str(root/str(i)),
                    "worldRoot":str(root/owner),"peerCertificates":pems}
                fp=root/(owner+"frame");dp=root/(owner+"delivery")
                atomic_private(fp,canonical(fc))
                group={"version":3,"lanes":rows,"dynamicPeerAddresses":True}
                atomic_private(dp,canonical(group))
                _,lanes=combined.group_configurations(dp,fp,fc,pins)
                self.assertEqual(len(lanes),4 if i!=1 else 8)
                all_plans.append(planned)
                bad={**group,"lanes":[{**rows[0],"direction":"target" if rows[0]["direction"]=="source" else "source"},*rows[1:]]}
                atomic_private(dp,canonical(bad))
                with self.assertRaises(ValueError): combined.group_configurations(dp,fp,fc,pins)
            for i in range(2):
                for kind in ("resident","resource"):
                    for direction,opposite in (("source","target"),("target","source")):
                        a=all_plans[i][(ids[i+1],kind,direction)]
                        b=all_plans[i+1][(ids[i],kind,opposite)]
                        self.assertEqual(a["port"],b["peerPort"])
                        if kind=="resource": self.assertEqual(a["resourceSourceIndex"],b["resourceSourceIndex"])
                        else:
                            target=a if direction=="target" else b
                            self.assertTrue(target["returnOffers"])
                            self.assertEqual(target["entrySide"],"right" if direction=="target" else "left")


    def test_automatic_identity_roster_no_remote_ip_and_direction_bound(self):
        from deployment import shared_combined_delivery as combined
        from services import shared_identity as keys, shared_tls as tls, shared_v2_store as v2
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            identities=[keys.device(root/str(i)) for i in range(3)]
            certs=[tls.certificate(root/str(i))[3].read_text() for i in range(3)]
            owners=sorted(item[1] for item in identities)
            net=ipaddress.IPv4Network("192.168.1.0/24")
            plans={}
            for i,(_,owner,pub) in enumerate(identities):
                trust=tls.Trust([certs[j] for j in range(3) if j!=i])
                manifest=provision.automatic_manifest(owner,trust)
                self.assertEqual(manifest["members"],owners)
                policy={"address":"192.168.1."+str(i+10),"port":5000}
                lanes=provision.plan(manifest,policy,net,owner,trust,root/owner)
                rows=[];pems=[];pins={owner:pub};planned={}
                for peer,r,x in lanes:
                    if peer not in pins:
                        pins[peer]=bytes.fromhex(trust.pins[peer]);pems.append(trust.certificates[peer][1])
                    for kind,cfg in (("resident",r),("resource",x)):
                        self.assertIsNone(cfg["peerAddress"])
                        self.assertEqual(cfg["address"],policy["address"])
                        direction=combined.lane_direction(cfg,kind)
                        path=root/(owner+peer+kind+direction)
                        provision.immutable(path,cfg)
                        with self.assertRaisesRegex(ValueError,"unresolved peer"):
                            delivery.config(path)
                        self.assertEqual(delivery.config(path,dynamic_addresses=True)[0],cfg)
                        rows.append({"peer":peer,"kind":kind,"direction":direction,"config":str(path)})
                        planned[(peer,kind,direction)]=cfg
                fc={"version":2,"confirmation":v2.CONFIRM,"identityRoot":str(root/str(i)),
                    "worldRoot":str(root/owner),"peerCertificates":pems}
                fp=root/(owner+"frame");dp=root/(owner+"delivery")
                provision.immutable(fp,fc)
                provision.immutable(dp,{"version":3,"lanes":rows,"dynamicPeerAddresses":True})
                self.assertEqual(len(combined.group_configurations(dp,fp,fc,pins)[1]),8)
                plans[owner]=planned
                with self.assertRaises(ValueError):
                    provision.plan({**manifest,"members":list(reversed(owners))},policy,net,owner,trust,root/owner)
            from itertools import combinations
            for left,right in combinations(owners,2):
                for kind in ("resident","resource"):
                    for role,opposite in (("source","target"),("target","source")):
                        self.assertEqual(plans[left][(right,kind,role)]["port"],
                                         plans[right][(left,kind,opposite)]["peerPort"])

    def test_five_member_mesh_ports_and_legacy_pair_caches(self):
        from deployment import shared_combined_delivery as combined
        ids=[x*64 for x in "abcde"]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);plans={}
            for index,owner in enumerate(ids):
                trust=SimpleNamespace(pins={p:None for p in ids if p!=owner})
                policy={"address":"192.168.1."+str(index+10),"port":5000}
                manifest=provision.automatic_manifest(owner,trust)
                self.assertEqual(manifest["version"],4)
                mesh=provision.plan(manifest,policy,net,owner,trust,root/owner)
                self.assertEqual(len(mesh),8)
                ports=[cfg["port"] for _,r,x in mesh for cfg in (r,x)]
                self.assertEqual(len(set(ports)),16)
                self.assertTrue(all(5100<=port<5140 for port in ports))
                legacy=provision.plan({**manifest,"version":3},policy,net,owner,trust,root/owner)
                table={(peer,kind,combined.lane_direction(cfg,kind)):cfg
                       for peer,r,x in mesh for kind,cfg in (("resident",r),("resource",x))}
                for peer,r,x in legacy:
                    for kind,cfg in (("resident",r),("resource",x)):
                        new=table[(peer,kind,combined.lane_direction(cfg,kind))]
                        self.assertEqual({k:v for k,v in cfg.items() if k not in ("port","peerPort")},
                                         {k:v for k,v in new.items() if k not in ("port","peerPort")})
                plans[owner]=table
                with self.assertRaises(ValueError):
                    provision.plan(manifest,{**policy,"port":5139},net,owner,trust,root/owner)
            for owner,table in plans.items():
                for (peer,kind,role),cfg in table.items():
                    other=plans[peer][(owner,kind,"target" if role=="source" else "source")]
                    self.assertEqual(cfg["port"],other["peerPort"])

    def test_automatic_provision_does_not_replace_manual_or_unenrolled_world(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={"NEONOCEAN_SHARED_POLICY":str(Path(tmp)/"policy")}
            self.assertFalse(provision.configure(env,tmp,tmp,None))
            env["NEONOCEAN_SHARED_AUTO_TOPOLOGY"]="0"
            self.assertFalse(provision.configure(env,tmp,tmp,{"kind":"resident_escrow_v2"}))
            self.assertNotIn("NEONOCEAN_SHARED_V2_FRAME_CONFIG",env)


    def test_blocked_retirement_readiness_rechecks_terminal_evidence(self):
        from unittest.mock import patch, MagicMock
        from services import shared_tls as tls, shared_identity as keys
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);world=root/"world";identity=root/"identity"
            key,owner,pub=keys.device(identity)
            _,peer,_,cert,_=tls.certificate(root/"peer")
            policy={"enabled":True,"address":"192.168.1.10","network":"192.168.1.0/24",
                    "port":5000,"certificates":[cert.read_text()]}
            net=ipaddress.IPv4Network(policy["network"])
            scope={"worldId":"legacy","worldEpoch":3}
            env={"NEONOCEAN_WORLD_MASTER":str(world),"NEONOCEAN_SHARED_ROOT":str(identity),
                 "NEONOCEAN_SHARED_POLICY":str(root/"policy")}
            worlds=MagicMock()
            worlds.context.return_value=scope
            worlds.transitioning.return_value=False
            worlds.world_root.return_value=world
            store=MagicMock()
            with patch.object(provision,"Worlds",return_value=worlds), \
                 patch.object(provision,"WorldStore",return_value=store), \
                 patch.object(provision.control,"allowed",return_value=True), \
                 patch.object(provision.shared_auto,"read_policy",return_value=(policy,policy["address"],net)), \
                 patch.object(provision.v2,"owner_scope",return_value={"scope":"d"*64}), \
                 patch.object(provision,"prior_frame",return_value={"retained":True}), \
                 patch.object(provision,"require_retiring_lanes_settled",side_effect=[provision.RetirementPending("pending"),None]) as check:
                self.assertFalse(provision.retirement_ready(env,root,world))
                self.assertTrue(provision.retirement_ready(env,root,world))
                self.assertEqual(check.call_count,2)
                self.assertFalse((world/".shared-provision-v1").exists())
                worlds.transitioning.return_value=True
                self.assertFalse(provision.retirement_ready(env,root,world))
                self.assertEqual(check.call_count,2)

    def test_generation_changes_preserve_pair_cache_names(self):
        ids=[x*64 for x in "abc"]
        net=ipaddress.IPv4Network("192.168.1.0/24")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            owner=ids[0]
            policy={"address":"192.168.1.10","port":5000}
            trust=SimpleNamespace(pins={ids[1]:None})
            old=provision.automatic_manifest(owner,trust)
            one,first=provision.generation_binding(root,old,"d"*64,owner,policy,root/"identity")
            trust=SimpleNamespace(pins={ids[1]:None,ids[2]:None})
            new=provision.automatic_manifest(owner,trust)
            two,second=provision.generation_binding(root,new,"d"*64,owner,policy,root/"identity")
            self.assertNotEqual(first,second)
            self.assertEqual((two,second),provision.generation_binding(root,new,"d"*64,owner,policy,root/"identity"))
            old_lanes=provision.plan(old,policy,net,owner,SimpleNamespace(pins={ids[1]:None}),root)
            new_lanes=provision.plan(new,policy,net,owner,trust,root)
            self.assertEqual(old_lanes,[lane for lane in new_lanes if lane[0]==ids[1]])
            self.assertEqual(len(new_lanes),4)
            _,third=provision.generation_binding(root,new,"d"*64,owner,{**policy,"address":"192.168.1.20"},root/"identity")
            self.assertNotEqual(second,third)
            one_epoch,fourth=provision.generation_binding(root,new,"d"*64,owner,policy,root/"identity",membership_epoch="a"*64)
            _,fifth=provision.generation_binding(root,new,"d"*64,owner,policy,root/"identity",membership_epoch="b"*64)
            self.assertEqual(one_epoch["membershipEpoch"],"a"*64)
            self.assertNotEqual(second,fourth);self.assertNotEqual(fourth,fifth)
            self.assertEqual((one_epoch,fourth),provision.generation_binding(root,new,"d"*64,owner,policy,root/"identity",membership_epoch="a"*64))
            with self.assertRaises(ValueError): provision.generation_binding(root,new,"d"*64,owner,policy,root/"identity",membership_epoch="bad")


    def test_membership_generation_publish_requires_exact_epoch(self):
        from unittest.mock import patch, MagicMock
        from services import shared_membership as membership, shared_identity as keys
        from contextlib import nullcontext
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);key,owner,_=keys.device(root/"identity")
            peer="a"*64 if owner!="a"*64 else "b"*64
            approved={owner,peer}
            epoch=membership.active_epoch(key.parent,owner,approved)
            policy={"enabled":True};worlds=MagicMock()
            worlds.transitioning.return_value=False
            worlds.context.return_value={"worldId":"legacy","worldEpoch":3}
            scope=worlds.context()
            def publish(value):
                return provision.publish_generation(root,"d"*64,owner,"e"*64,policy,root/"policy",
                    root,key,approved,value,worlds,scope)
            with patch.object(provision.control,"transaction_admission",side_effect=lambda *args:nullcontext(True)), \
                 patch.object(provision.shared_auto,"read_policy",return_value=(policy,None,None)):
                with self.assertRaises(provision.MembershipPending): publish("f"*64)
                self.assertFalse((root/"active-generation.json").exists())
                publish(epoch)
                before=(root/"active-generation.json").read_bytes()
                with self.assertRaises(provision.MembershipPending): publish("f"*64)
                self.assertEqual((root/"active-generation.json").read_bytes(),before)
