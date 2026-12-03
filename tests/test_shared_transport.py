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


    def test_negotiated_delta_on_real_tls_worker(self):
        import copy
        import time
        from unittest.mock import patch
        from services import shared_peer as peer, shared_projection as projection
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/"a",Path(tmp)/"b"
            _,aid,_,ac,_=tls.certificate(a)
            _,bid,_,bc,_=tls.certificate(b)
            at,bt=tls.Trust([bc.read_text()]),tls.Trust([ac.read_text()])
            client,local=tls.context(a,at,False)
            # Only bind admission is substituted; all TLS, worker, frame,
            # signed capability and sequence logic is the actual implementation.
            with patch.object(peer,"private_endpoint",return_value="127.0.0.1"):
                server=peer.Server(b,bt,"127.0.0.1",ipaddress.IPv4Network("192.168.1.0/24"),
                                   descriptor(),projection_enabled=True)
            rows=[{"uuid":f"{i:08x}-1234-4234-8234-123456789abc","species":"orca","position":[100.,200.]} for i in range(8)]
            server.update_projection(1,rows)
            x,y=socket.socketpair()
            x.settimeout(5);y.settimeout(5)
            self.assertTrue(server.slots.acquire(False))
            worker=threading.Thread(target=server.worker,args=(y,),daemon=True)
            with server.lock:
                server.sockets.add(y);server.workers.add(worker)
            worker.start()
            try:
                with client.wrap_socket(x,server_hostname=None) as sock:
                    proof=tls.handshake(sock,local,at,wire.Admission(),initiator=True,enabled=True,local_offer=wire.offer(True,delta=True))
                    agreed=proof["agreed"];limit=agreed["maxFrameBytes"]
                    self.assertIn(wire.DELTA_CAP,agreed["capabilities"])
                    peer.exchange(sock,descriptor(),limit,True)
                    ready=tls.receive(sock,limit)
                    remote={"agreed":agreed,"deadline":time.monotonic()+15}
                    full={"owner":aid,"activation":"a"*64,"revision":1,"capacity":100,"rows":rows}
                    tls.send(sock,{"kind":"heartbeat","session":ready["session"],"sequence":1,"projection":full},limit)
                    ack=tls.receive(sock,limit)
                    self.assertEqual(ack["sequence"],1)
                    opening=projection.accept(remote,ack["projection"],bid,time.monotonic())
                    self.assertNotIn("baseRevision",ack["projection"])
                    changed=copy.deepcopy(rows);changed[0]["position"]=[120.,220.]
                    server.update_projection(2,changed)
                    second={**full,"revision":2,"rows":changed}
                    delta=projection.encode(second,full,agreed)
                    self.assertEqual(delta["baseRevision"],1)
                    time.sleep(.25)
                    tls.send(sock,{"kind":"heartbeat","session":ready["session"],"sequence":2,"projection":delta},limit)
                    ack=tls.receive(sock,limit)
                    self.assertEqual(ack["projection"]["baseRevision"],opening["revision"])
                    self.assertEqual(projection.accept(remote,ack["projection"],bid,time.monotonic())["rows"],changed)
                    with server.lock:
                        self.assertEqual(server.sessions.rows[aid]["projection"],second)
                    # Unsupported write messages are not admitted as heartbeats.
                    tls.send(sock,{"kind":"attack","session":ready["session"],"sequence":3},limit)
                    with self.assertRaises((EOFError,OSError)):
                        tls.receive(sock,limit)
            finally:
                x.close();server.close();worker.join(timeout=12);y.close()
            self.assertFalse(worker.is_alive())
            self.assertEqual(server.sessions.status()["members"],0)


    def test_terminal_discovery_privacy_and_protocol_isolation(self):
        from unittest.mock import patch
        net=ipaddress.IPv4Network("192.168.1.0/24")
        def row(ip,service=dns.TERMINAL_SERVICE,txt='"role=terminal_query" "v=1"'):
            return f"=;eth0;IPv4;anonymous;{service};local;host.local;{ip};18544;{txt}"
        raw="\n".join([row("192.168.1.9"),row("192.168.1.9"),row("192.168.1.0"),row("192.168.1.255"),
                      row("192.168.2.9"),row("8.8.8.8"),
                      row("192.168.1.3",txt='"v=1" "role=terminal_query" "id=private"'),
                      row("192.168.1.4",service=wire.SERVICE,txt='"v=1" "role=guest_observe"')]).encode()
        self.assertEqual(dns.parse(raw,net,terminal=True),[{"address":"192.168.1.9","port":18544}])
        self.assertEqual(dns.parse(raw,net),[{"address":"192.168.1.4","port":18544}])
        with patch.object(dns.shutil,"which",return_value="/usr/bin/avahi-publish-service"),patch.object(dns.subprocess,"Popen") as launch:
            dns.publish(18544,terminal=True)
            argv=launch.call_args.args[0]
            self.assertEqual(argv[2:],[dns.TERMINAL_SERVICE,"18544","role=terminal_query","v=1"])
            self.assertTrue(argv[1].startswith("NeonTerminal-"))
        with self.assertRaises(ValueError): dns.parse(b"x"*32769,net,terminal=True)

    def test_discovery_publisher_retries_crash_without_duplicate_or_busy_loop(self):
        from unittest.mock import MagicMock,patch
        clock=[0]
        dead=MagicMock();dead.poll.return_value=1
        live=MagicMock();live.poll.return_value=None
        lifecycle=dns.Publisher(18543,clock=lambda:clock[0])
        with patch.object(dns,"publish",side_effect=[OSError("avahi absent"),dead,live]) as publish:
            lifecycle.tick()
            clock[0]=9;lifecycle.tick()
            self.assertEqual(publish.call_count,1)
            clock[0]=10;lifecycle.tick()
            clock[0]=19;lifecycle.tick()
            self.assertEqual(publish.call_count,2)
            clock[0]=20;lifecycle.tick()
            dead.wait.assert_called_once_with(timeout=0)
            self.assertIs(lifecycle.child,live)
            clock[0]=100;lifecycle.tick()
            self.assertEqual(publish.call_count,3)
            lifecycle.close()
            live.terminate.assert_called_once()
            live.wait.assert_called_once_with(timeout=2)
            self.assertIsNone(lifecycle.child)
