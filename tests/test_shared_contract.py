import tempfile
import unittest
from pathlib import Path
from services import shared_contract as w, shared_identity as c, shared_handshake as h

class SharedContractTests(unittest.TestCase):
    def test_discovery_and_limits(self):
        self.assertTrue(w.validate_discovery({"v":"1","role":"guest_observe"}))
        with self.assertRaises(ValueError): w.validate_discovery(dict(w.discovery(),worldId="private"))
        remote=dict(w.offer(),maxVisitors=8,leaseSeconds=5)
        self.assertEqual(w.negotiate(w.offer(),remote)["maxVisitors"],8)
        self.assertEqual(w.negotiate(w.offer(),remote)["leaseSeconds"],5)
        for bad in (dict(remote,version=True),dict(remote,maxVisitors=33),dict(remote,capabilities=["write"]),dict(remote,maxFrameBytes=0)):
            with self.assertRaises(ValueError): w.negotiate(w.offer(),bad)

    def test_tile_capability_requires_roster_and_preserves_legacy_negotiation(self):
        full=w.offer(True,True,roster=True,tile=True)
        roster=w.offer(True,True,roster=True)
        self.assertIn(w.TILE_CAP,w.negotiate(full,full)["capabilities"])
        self.assertEqual(w.negotiate(full,roster),roster)
        self.assertNotIn(w.TILE_CAP,w.negotiate(full,{**full,"maxFrameBytes":256})["capabilities"])
        self.assertNotIn(w.TILE_CAP,w.offer(True,True,roster=False,tile=True)["capabilities"])

    def test_mesh_generation_negotiation_and_digest(self):
        roster=w.roster_digest(["a"*64,"b"*64])
        self.assertNotEqual(w.mesh_digest(roster),w.mesh_digest(roster,5200))
        full=w.offer(True,True,roster=True,tile=True,view=True,mesh=True)
        old=w.offer(True,True,roster=True,tile=True,view=True)
        self.assertTrue(w.agreed_capabilities(full["capabilities"]))
        self.assertEqual(w.negotiate(full,old),old)
        self.assertNotIn(w.MESH_CAP,w.offer(True,True,roster=True,mesh=True)["capabilities"])
        self.assertNotIn(w.MESH_CAP,w.negotiate(full,{**full,"maxFrameBytes":256})["capabilities"])

    def test_round_negotiation_and_component_generation(self):
        a,b,c="a"*64,"b"*64,"c"*64
        roster=w.roster_digest([a,b,c]);mesh=w.mesh_digest(roster)
        generations={a:{"epoch":"1"*64,"revision":2},b:{"epoch":"2"*64,"revision":4}}
        first=w.topology_round(roster,mesh,generations)
        self.assertEqual(first["coordinator"],a)
        self.assertEqual(first,w.topology_round(roster,mesh,dict(reversed(list(generations.items())))))
        self.assertNotEqual(first,w.topology_round(roster,mesh,{**generations,b:{"epoch":"3"*64,"revision":4}}))
        self.assertNotEqual(first,w.topology_round(roster,mesh,{**generations,b:{"epoch":"2"*64,"revision":5}}))
        with self.assertRaises(ValueError): w.topology_round(roster,mesh,{**generations,b:{"epoch":"2"*64,"revision":True}})
        new=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,rounds=True)
        old=w.offer(True,True,roster=True,tile=True,view=True,mesh=True)
        self.assertTrue(w.agreed_capabilities(new["capabilities"]))
        self.assertIn(w.ROUND_CAP,w.negotiate(new,new)["capabilities"])
        self.assertEqual(w.negotiate(new,old),old)
        self.assertNotIn(w.ROUND_CAP,w.negotiate(new,{**new,"maxFrameBytes":256})["capabilities"])

    def test_durable_round_capability_and_retained_order(self):
        from services import shared_round_journal as journal
        a,b="a"*64,"b"*64
        roster=w.roster_digest([a,b]);mesh=w.mesh_digest(roster)
        generations={a:{"epoch":"1"*64,"revision":2},b:{"epoch":"2"*64,"revision":4}}
        new=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,durable_rounds=True)
        old=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,rounds=True)
        self.assertTrue(w.agreed_capabilities(new["capabilities"]))
        self.assertEqual(len(new["capabilities"]),len(old["capabilities"]))
        self.assertIn(w.DURABLE_ROUND_CAP,w.negotiate(new,new)["capabilities"])
        self.assertNotIn(w.DURABLE_ROUND_CAP,w.negotiate(new,old)["capabilities"])
        self.assertNotIn(w.ROUND_CAP,w.negotiate(new,old)["capabilities"])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            first=journal.retain(root,a,roster,mesh,generations)
            self.assertEqual(first["serial"],1)
            self.assertEqual(journal.retain(root,a,roster,mesh,generations),first)
            next_generations={**generations,b:{"epoch":"2"*64,"revision":5}}
            second=journal.retain(root,a,roster,mesh,next_generations)
            self.assertEqual(second["serial"],2)
            with self.assertRaises(ValueError): journal.retain(root,a,roster,mesh,generations)
            self.assertEqual(journal.retain(root,a,roster,mesh,next_generations),second)
            (root/journal.NAME).write_bytes(b"{}")
            with self.assertRaises(ValueError): journal.retain(root,a,roster,mesh,next_generations)

    def test_majority_term_vote_is_durable_and_roster_scoped(self):
        from services import shared_term_journal as journal
        a,b,c,d,e=[ch*64 for ch in "abcde"]
        approved={a,b,c,d,e};roster=w.roster_digest(approved);mesh=w.mesh_digest(roster)
        gen={m:{"epoch":m,"revision":1} for m in (a,b,c)}
        other={m:{"epoch":m,"revision":2} for m in (a,d,e)}
        self.assertTrue(w.has_quorum(approved,gen))
        self.assertFalse(w.has_quorum(approved,{d,e}))
        self.assertFalse(w.has_quorum(approved,{a,b,"f"*64}))
        new=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,terms=True)
        old=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,durable_rounds=True)
        self.assertIn(w.TERM_CAP,w.negotiate(new,new)["capabilities"])
        self.assertNotIn(w.TERM_CAP,w.negotiate(new,old)["capabilities"])
        self.assertTrue(w.agreed_capabilities(new["capabilities"]))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            first=journal.vote(root,a,approved,mesh,gen,1)
            self.assertEqual(journal.read(root,a,approved),first)
            self.assertEqual(journal.vote(root,a,approved,mesh,gen,1),first)
            with journal.admission(root) as held:
                self.assertTrue(held)
                with journal.admission(root) as again: self.assertFalse(again)
                with self.assertRaises(ValueError): journal.vote(root,a,approved,mesh,other,2)
                self.assertEqual(journal.read(root,a,approved),first)
            self.assertEqual(journal.candidate_term(first,[],first["digest"]),1)
            with self.assertRaises(ValueError): journal.vote(root,a,approved,mesh,other,1)
            with self.assertRaises(ValueError): journal.vote(root,a,approved,mesh,{a:gen[a],b:gen[b]},2)
            second=journal.vote(root,a,approved,mesh,other,2)
            with self.assertRaises(ValueError): journal.vote(root,a,approved,mesh,gen,1)
            self.assertEqual(journal.candidate_term(second,[{"term":3,"voteDigest":first["digest"]}],second["digest"]),4)
            self.assertIsNone(journal.read(root,a,{a,b,c}))
            journal.location(root,approved).write_bytes(b"{}")
            with self.assertRaises(ValueError): journal.vote(root,a,approved,mesh,other,3)

    def test_challenge_bound_authority_and_durable_hold_drain(self):
        from unittest.mock import patch
        from services import shared_term_journal as journal
        a,b="a"*64,"b"*64
        approved={a,b};roster=w.roster_digest(approved);mesh=w.mesh_digest(roster)
        gen={a:{"epoch":"1"*64,"revision":1},b:{"epoch":"2"*64,"revision":1}}
        digest=w.topology_round(roster,mesh,gen)["digest"]
        report={**gen[a],"term":1,"digest":digest,"voteDigest":digest}
        hello,expected=w.round_exchange(report,None,100)
        inactive,token,_=w.read_round_exchange(hello,None,101)
        self.assertIsNone(inactive["digest"])
        ack,_=w.round_exchange(report,token,102)
        active,_,deadline=w.read_round_exchange(ack,expected,103)
        self.assertEqual(active,report);self.assertEqual(deadline,108)
        with self.assertRaises(ValueError): w.read_round_exchange(ack,expected,108)
        with self.assertRaises(ValueError): w.read_round_exchange(ack,("f"*64,100),103)
        new=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,leased_rounds=True)
        old=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,terms=True)
        self.assertTrue(w.agreed_capabilities(new["capabilities"]))
        self.assertIn(w.LEASE_ROUND_CAP,w.negotiate(new,new)["capabilities"])
        self.assertNotIn(w.LEASE_ROUND_CAP,w.negotiate(new,old)["capabilities"])
        boot1="11111111-1111-1111-1111-111111111111"
        boot2="22222222-2222-2222-2222-222222222222"
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            first=journal.vote(root,a,approved,mesh,gen,1)
            with patch.object(journal,"boot_id",return_value=boot1),patch.object(journal.time,"monotonic_ns",return_value=100*10**9):
                hold=journal.grant(root,a,approved,first)
                self.assertTrue(journal.active_hold(root,a,first))
                self.assertEqual(journal.grant(root,a,approved,first),hold)
                with self.assertRaises(ValueError): journal.vote(root,a,approved,mesh,gen,2)
            with patch.object(journal,"boot_id",return_value=boot2),patch.object(journal.time,"monotonic_ns",return_value=5*10**9):
                self.assertFalse(journal.active_hold(root,a,first))
                with self.assertRaises(ValueError): journal.vote(root,a,approved,mesh,gen,2)
            with patch.object(journal,"boot_id",return_value=boot2),patch.object(journal.time,"monotonic_ns",return_value=25*10**9):
                second=journal.vote(root,a,approved,mesh,gen,2)
                self.assertFalse(journal.active_hold(root,a,second))
                journal.grant(root,a,approved,second)
                self.assertTrue(journal.active_hold(root,a,second))

    def test_live_topology_view_negotiates_independently_of_display(self):
        view=w.offer(True,True,roster=True,view=True)
        tile=w.offer(True,True,roster=True,tile=True)
        full=w.offer(True,True,roster=True,tile=True,view=True)
        self.assertTrue(w.agreed_capabilities(view["capabilities"]))
        self.assertTrue(w.agreed_capabilities(full["capabilities"]))
        self.assertEqual(w.negotiate(full,view),view)
        self.assertEqual(w.negotiate(full,tile),tile)
        self.assertEqual(w.negotiate(view,tile),w.offer(True,True,roster=True))
        self.assertNotIn(w.VIEW_CAP,w.offer(True,True,view=True)["capabilities"])

    def test_roster_capability_and_canonical_membership(self):
        a,b,cid="a"*64,"b"*64,"c"*64
        self.assertEqual(w.roster_digest([a,b]),w.roster_digest([b,a]))
        self.assertNotEqual(w.roster_digest([a,b]),w.roster_digest([a,b,cid]))
        for bad in ([a],[a,a],[a,"bad"]):
            with self.assertRaises(ValueError): w.roster_digest(bad)
        extended=w.offer(True,True,roster=True)
        legacy=w.offer(True,True)
        self.assertIn(w.ROSTER_CAP,w.negotiate(extended,extended)["capabilities"])
        self.assertEqual(w.negotiate(extended,legacy),legacy)
        self.assertNotIn(w.ROSTER_CAP,w.negotiate(extended,{**extended,"maxFrameBytes":256})["capabilities"])
        self.assertIn(w.ROSTER_CAP.encode(),w.transcript(a,b,"1"*64,"2"*64,a,w.negotiate(extended,extended)))

    def test_real_signature_and_single_use_challenge(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            a,aid,ap=c.device(base/"a")
            b,bid,bp=c.device(base/"b")
            self.assertEqual(c.device(base/"a")[1],aid)
            self.assertNotEqual(aid,bid)
            self.assertEqual(a.stat().st_mode&0o777,0o600)
            gate=w.Admission()
            na=gate.issue(bid)
            nb=w.challenge()
            payload=w.transcript(aid,bid,na,nb,bid,w.offer())
            sig=c.sign(b,payload)
            self.assertTrue(c.verify(bp,payload,sig))
            self.assertFalse(c.verify(bp,payload+b"!",sig))
            self.assertFalse(c.verify(ap,payload,sig))
            args=dict(enabled=True,pins={bid:bp.hex()},peer=bid,public_key=bp,local_id=aid,local_nonce=na,peer_nonce=nb,peer_offer=w.offer(),signature=sig,initiator=True)
            self.assertIsNone(h.authenticate(gate,**dict(args,pins={})))
            result=h.authenticate(gate,**args)
            self.assertEqual(result["role"],"guest_observe")
            self.assertIsNone(h.authenticate(gate,**args))

    def test_pi_cloned_identity_directory_uses_new_board_key_and_certificate(self):
        from unittest.mock import patch
        from shutil import copytree
        from services import shared_tls as tls
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);first=root/"first";clone=root/"clone"
            serial=Path("/proc/device-tree/serial-number");model=Path("/proc/device-tree/model")
            serial_value=[b"0123456789abcdef\x00"]
            serial_present=[True]
            original_exists=Path.exists;original_read=Path.read_bytes
            def exists(path):
                if path==serial:return serial_present[0]
                if path==model:return True
                return original_exists(path)
            def read(path):
                if path==serial:return serial_value[0]
                if path==model:return b"Raspberry Pi 4 Model B"
                return original_read(path)
            with patch.object(Path,"exists",exists),patch.object(Path,"read_bytes",read):
                a=tls.certificate(first)
                copytree(first,clone)
                same=tls.certificate(clone)
                self.assertEqual(same[1:],(a[1],a[2],clone/a[3].relative_to(first),a[4]))
                serial_value[0]=b"fedcba9876543210\x00"
                b=tls.certificate(clone)
                self.assertNotEqual(a[1],b[1])
                self.assertNotEqual(a[2],b[2])
                self.assertNotEqual(a[4],b[4])
                self.assertEqual(tls.certificate(clone)[1],b[1])
                self.assertEqual(tls.Trust([a[3].read_text()]).identify(a[4])[0],a[1])
                with self.assertRaisesRegex(ValueError,"unknown TLS peer"):
                    tls.Trust([a[3].read_text()]).identify(b[4])
                serial_present[0]=False
                with self.assertRaisesRegex(ValueError,"board identity unavailable"):
                    tls.certificate(clone)

    def test_rate_and_expiry(self):
        now=[0]
        gate=w.Admission(lambda:now[0])
        peer="a"*64
        nonce=gate.issue(peer)
        self.assertFalse(gate.consume("b"*64,nonce))
        self.assertTrue(gate.consume(peer,nonce))
        self.assertFalse(gate.consume(peer,nonce))
        for _ in range(3): gate.issue(peer)
        with self.assertRaises(ValueError): gate.issue(peer)
        now[0]=10
        stale=next(iter(gate.pending))
        self.assertFalse(gate.consume(peer,stale))
        self.assertTrue(gate.issue(peer))
        self.assertFalse(w.guest_allowed(True,peer,None,{}))
