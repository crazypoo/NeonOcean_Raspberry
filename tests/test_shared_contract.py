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
