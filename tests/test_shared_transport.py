import ipaddress
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from services import shared_contract as wire, shared_tls as tls, shared_discovery as dns, shared_session as session

def descriptor(**changes):
    data={"ocean":"atlantic","biome":"atlantic_shelf","engine":"2.0","ledger":"six","resourceDigest":"a"*64,"mode":"natural","clockRatio":1}
    data.update(changes)
    return data

class SharedTransportTests(unittest.TestCase):
    def test_actual_mutual_tls_socketpair(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/"a",Path(tmp)/"b"
            _,aid,_,ac,_=tls.certificate(a)
            _,bid,_,bc,_=tls.certificate(b)
            at,bt=tls.Trust([bc.read_text()]),tls.Trust([ac.read_text()])
            client,ai=tls.context(a,at,False)
            server,bi=tls.context(b,bt,True)
            x,y=socket.socketpair()
            result={}
            def accept():
                try:
                    with server.wrap_socket(y,server_side=True) as sock:
                        result["server"]=tls.handshake(sock,bi,bt,wire.Admission(),initiator=False,enabled=True)
                        result["message"]=tls.receive(sock)
                        tls.send(sock,{"kind":"ack"})
                except Exception as exc: result["error"]=exc
            worker=threading.Thread(target=accept,daemon=True)
            x.settimeout(5);y.settimeout(5);worker.start()
            try:
                with client.wrap_socket(x,server_hostname=None) as sock:
                    proof=tls.handshake(sock,ai,at,wire.Admission(),initiator=True,enabled=True)
                    self.assertEqual(proof["peer"],bid)
                    self.assertEqual(sock.version(),"TLSv1.3")
                    tls.send(sock,{"kind":"heartbeat"})
                    self.assertEqual(tls.receive(sock),{"kind":"ack"})
            finally:
                x.close();worker.join(timeout=12);y.close()
            self.assertFalse(worker.is_alive())
            self.assertNotIn("error",result)
            self.assertEqual(result["server"]["peer"],aid)
            self.assertEqual(result["message"],{"kind":"heartbeat"})
            with self.assertRaises(ValueError): at.identify(tls.certificate(a)[4])

    def test_discovery_only_private_subnet_and_exact_metadata(self):
        net=ipaddress.IPv4Network("192.168.1.0/24")
        def row(addr,txt='"v=1" "role=guest_observe"'):
            return f"=;eth0;IPv4;NeonShare-a;_neonshare._tcp;local;host.local;{addr};5555;{txt}"
        payload="\n".join([row("192.168.1.5"),row("192.168.1.5"),row("192.168.2.5"),row("8.8.8.8"),row("192.168.1.6",'"v=1" "role=guest_observe" "world=private"')]).encode()
        self.assertEqual(dns.parse(payload,net),[{"address":"192.168.1.5","port":5555}])
        with self.assertRaises(ValueError): dns.parse(b"x"*32769,net)

    def test_compatibility_and_lease_sequence(self):
        a=descriptor()
        self.assertFalse(session.compatibility(a,descriptor(ocean="pacific",biome="pacific_kelp"))["allowed"])
        self.assertFalse(session.compatibility(a,a)["ecologyWrites"])
        restricted=session.compatibility(a,descriptor(mode="pet",clockRatio=10,ledger="five"))
        self.assertTrue(restricted["petProtection"])
        self.assertEqual(restricted["differences"],["ledger","mode","clockRatio"])
        now=[0]
        sessions=session.Sessions(lambda:now[0])
        peer="b"*64
        proof={"role":"guest_observe","peer":peer,"agreed":wire.offer()}
        token=sessions.admit(proof,a,a)
        with self.assertRaises(ValueError): sessions.admit(proof,a,a)
        self.assertTrue(sessions.heartbeat(peer,token,1))
        self.assertFalse(sessions.heartbeat(peer,token,1))
        self.assertFalse(sessions.heartbeat(peer,token,3))
        now[0]=15
        self.assertFalse(sessions.heartbeat(peer,token,2))
        self.assertEqual(sessions.status()["members"],0)
        new=sessions.admit(proof,a,a)
        self.assertNotEqual(token,new)
        self.assertFalse(sessions.heartbeat(peer,token,1))
        epoch=sessions.status()["epoch"]
        sessions.clear()
        self.assertNotEqual(sessions.status()["epoch"],epoch)
        self.assertEqual(sessions.status()["members"],0)
