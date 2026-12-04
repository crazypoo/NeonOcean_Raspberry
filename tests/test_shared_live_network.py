"""Software integration of the real peer listener and autonomous dialer.

Only the private-address gate is patched for CI loopback, not TLS, session
admission, heartbeat, descriptor checks, discovery candidate scheduling or
cleanup. Physical Wi-Fi and Avahi remain separate acceptance.
"""
import ipaddress
import re
import socket
import ssl
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from services import shared_auto as auto, shared_peer as peer, shared_tls as tls
from services import shared_discovery as dns, shared_contract as wire
from test_shared_transport import descriptor


class SharedLiveNetworkTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.net=ipaddress.IPv4Network("192.168.1.0/24")
        self.loopback=patch.object(peer,"private_endpoint",return_value="127.0.0.1")
        self.loopback.start()
        self.addCleanup(self.loopback.stop)
        self.a,self.b,self.c=(self.root/x for x in ("a","b","c"))
        _,self.aid,_,ac,_=tls.certificate(self.a)
        _,self.bid,_,bc,_=tls.certificate(self.b)
        self.at=tls.Trust([bc.read_text()])
        self.bt=tls.Trust([ac.read_text()])
        self.ct=tls.Trust([bc.read_text()])

    def listener(self,root,trust,desc,address="127.0.0.1",roster=False):
        server=peer.Server(root,trust,address,self.net,desc,ordered=True,projection_enabled=True,roster_enabled=roster)
        server.update_projection(1,[])
        thread=threading.Thread(target=server.serve,daemon=True)
        thread.start()
        def cleanup():
            server.close()
            thread.join(5)
        self.addCleanup(cleanup)
        return server,thread

    def manager(self,root,trust,desc,address="127.0.0.1",roster=False):
        server,thread=self.listener(root,trust,desc,address,roster=roster)
        owner=auto.Auto(root,root,root,root)
        owner.server,owner.listener=server,thread
        owner.context,owner.identity=tls.context(root,trust,False)
        self.addCleanup(owner.close)
        return owner

    def wait_for(self,predicate):
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if predicate(): return
            time.sleep(.02)
        self.assertTrue(predicate(),"timed out waiting for session state")

    def test_simultaneous_discovery_keeps_one_session_and_reconnects(self):
        a,b=self.manager(self.a,self.at,descriptor()),self.manager(self.b,self.bt,descriptor())
        low,high=sorted((a,b),key=lambda x:x.identity[1])
        target=[{"address":"127.0.0.1","port":high.server.port}]
        reverse=[{"address":"127.0.0.1","port":low.server.port}]
        now=time.monotonic()
        high.connect_candidate(high.server,"127.0.0.1",reverse,now)
        low.connect_candidate(low.server,"127.0.0.1",target,now)
        self.wait_for(lambda:low.status()["members"]==high.status()["members"]==1)
        self.wait_for(lambda:len(low.status().get("projections",[]))==len(high.status().get("projections",[]))==1)
        with low.server.lock:
            token=low.server.sessions.rows[high.identity[1]]["session"]
        for i in range(5):
            low.connect_candidate(low.server,"127.0.0.1",target,now+i+1)
        self.assertEqual(len(low.outbound),1)
        with low.server.lock:
            self.assertEqual(low.server.sessions.rows[high.identity[1]]["session"],token)
        duplicate=threading.Thread(target=low.connect,args=(low.server,low.context,low.identity,"127.0.0.1",high.server.port),daemon=True)
        duplicate.start();duplicate.join(5)
        self.assertFalse(duplicate.is_alive())
        self.assertEqual(low.status()["members"],1)
        self.assertEqual(high.status()["members"],1)
        with low.server.lock:
            self.assertEqual(low.server.sessions.rows[high.identity[1]]["session"],token)
        # Abrupt TCP loss clears both leases; a newly created connection
        # must start with new session identity rather than restore old state.
        with low.server.lock:
            sockets=list(low.server.sockets)
            for sock in sockets:
                try: sock.shutdown(socket.SHUT_RDWR)
                except OSError: pass
        self.wait_for(lambda:low.status()["members"]==high.status()["members"]==0)
        self.wait_for(lambda:all(not t.is_alive() for t in low.outbound.values()))
        # A lease may disappear before the receiving TLS worker finishes.
        # Wait for actual socket/worker cleanup on both sides. Exercise the
        # production candidate reaper and retry scheduler, not a manual
        # removal of a live session or a relaxation of admission limits.
        self.wait_for(lambda:not high.server.workers and not high.server.pending_sources)
        low.cooldown.clear()  # first retry immediately, subsequent use real cooldown
        deadline=time.monotonic()+25
        revision=2
        while time.monotonic()<deadline and not (low.status()["members"]==high.status()["members"]==1):
            low.server.update_projection(revision,[])
            high.server.update_projection(revision,[])
            revision+=1
            low.connect_candidate(low.server,"127.0.0.1",target,time.monotonic())
            time.sleep(.1)
        self.assertEqual((low.status()["members"],high.status()["members"]),(1,1),"autonomous reconnect deadline")
        with low.server.lock:
            self.assertNotEqual(low.server.sessions.rows[high.identity[1]]["session"],token)
        self.assertFalse(low.status()["ecologyWrites"])

    def test_authenticated_roster_disagreement_preserves_observation(self):
        _,cid,_,cc,_=tls.certificate(self.c)
        a_trust=tls.Trust([self.at.certificates[self.bid][1],cc.read_text()])
        a=self.manager(self.a,a_trust,descriptor(),roster=True)
        b=self.manager(self.b,self.bt,descriptor(),roster=True)
        low,high=sorted((a,b),key=lambda x:x.identity[1])
        low.connect_candidate(low.server,"127.0.0.1",[{"address":"127.0.0.1","port":high.server.port}],time.monotonic())
        self.wait_for(lambda:a.status().get("authenticatedRosters",{}).get(self.bid) is not None
                     and b.status().get("authenticatedRosters",{}).get(self.aid) is not None)
        self.assertEqual(a.status()["authenticatedRosters"][self.bid],wire.roster_digest([self.aid,self.bid]))
        self.assertEqual(b.status()["authenticatedRosters"][self.aid],wire.roster_digest([self.aid,self.bid,cid]))
        self.assertNotEqual(a.server.roster,b.server.roster)
        self.assertEqual((a.status()["members"],b.status()["members"]),(1,1))
        self.assertFalse(a.status()["ecologyWrites"])

    def test_different_ocean_rejected_after_authentication(self):
        a,b=self.manager(self.a,self.at,descriptor()),self.manager(self.b,self.bt,descriptor(ocean="pacific",biome="pacific_kelp"))
        low,high=sorted((a,b),key=lambda x:x.identity[1])
        worker=threading.Thread(target=low.connect,args=(low.server,low.context,low.identity,"127.0.0.1",high.server.port),daemon=True)
        worker.start();worker.join(6)
        self.assertFalse(worker.is_alive())
        self.assertEqual(low.status()["members"],0)
        self.assertEqual(high.status()["members"],0)

    def test_untrusted_certificate_cannot_reach_session_admission(self):
        server,_=self.listener(self.b,self.bt,descriptor())
        ctx,local=tls.context(self.c,self.ct,False)
        with socket.create_connection(("127.0.0.1",server.port),timeout=3) as raw:
            with self.assertRaises((ssl.SSLError,EOFError,OSError)):
                with ctx.wrap_socket(raw,server_hostname=None) as secured:
                    tls.handshake(secured,local,self.ct,wire.Admission(),initiator=True,enabled=True)
        self.wait_for(lambda:not server.workers)
        self.assertEqual(server.sessions.status()["members"],0)

    def test_discovery_publisher_and_parser_exact_metadata(self):
        with patch.object(dns.shutil,"which",return_value="/usr/bin/avahi-publish-service"),patch.object(dns.subprocess,"Popen") as launch:
            dns.publish(18543);dns.publish(18543)
            args=[call.args[0] for call in launch.call_args_list]
            for argv in args:
                self.assertEqual(argv[0],"avahi-publish-service")
                self.assertRegex(argv[1],r"^NeonShare-[0-9a-f]{12}$")
                self.assertEqual(argv[2:4],[wire.SERVICE,"18543"])
                self.assertEqual(set(argv[4:]),{"v=1","role=guest_observe"})
            self.assertNotEqual(args[0][1],args[1][1])
        def row(ip,txt):
            return f"=;eth0;IPv4;NeonShare-a;{wire.SERVICE};local;host.local;{ip};18543;{txt}"
        good='"v=1" "role=guest_observe"'
        payload="\n".join([row("192.168.1.2",good),row("192.168.1.0",good),row("192.168.1.255",good),
                           row("192.168.1.3",good+' "owner=private"'),row("192.168.1.4",good+' "v=1"')]).encode()
        self.assertEqual(dns.parse(payload,self.net),[{"address":"192.168.1.2","port":18543}])


    def test_owner_revocation_stops_existing_tls_and_new_admission(self):
        import json
        from services import shared_trust_policy as policy
        a,b=self.manager(self.a,self.at,descriptor()),self.manager(self.b,self.bt,descriptor())
        low,high=sorted((a,b),key=lambda x:x.identity[1])
        # Private owner policy file controls the actual server guard.
        pem=next(iter(high.server.trust.certificates.values()))[1]
        path=high.server.identity[0].parent/"trust-policy.json"
        cfg={"enabled":True,"address":"192.168.1.2","network":"192.168.1.0/24",
             "port":high.server.port,"certificates":[pem]}
        path.write_text(json.dumps(cfg));path.chmod(0o600)
        high.policy=path
        high.server.policy_guard=lambda:high.policy_matches(cfg)
        target=[{"address":"127.0.0.1","port":high.server.port}]
        low.connect_candidate(low.server,"127.0.0.1",target,time.monotonic())
        self.wait_for(lambda:low.status()["members"]==high.status()["members"]==1)
        old=policy.inspect(path)
        self.assertEqual(old["peers"],[low.identity[1]])
        new=policy.change(path,old["revision"],"revoke",peer=low.identity[1])
        self.assertFalse(new["enabled"])
        self.assertEqual(new["peers"],[])
        # No manager tick: the live worker itself must stop on its next beat.
        self.wait_for(lambda:low.status()["members"]==high.status()["members"]==0)
        self.wait_for(lambda:all(not t.is_alive() for t in low.outbound.values()))
        worker=threading.Thread(target=low.connect,args=(low.server,low.context,low.identity,"127.0.0.1",high.server.port),daemon=True)
        worker.start();worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(high.status()["members"],0)
        self.assertFalse(high.status()["ecologyWrites"])
        with self.assertRaisesRegex(ValueError,"conflict"):
            policy.change(path,old["revision"],"grant",certificate=pem)
        granted=policy.change(path,new["revision"],"grant",certificate=pem)
        self.assertFalse(granted["enabled"]) # Grant never silently enables sharing.
        self.assertEqual(granted["peers"],[low.identity[1]])
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        self.assertEqual(policy.inspect(path),granted)

    def test_three_node_full_mesh_has_same_region_ids_and_topology_revision(self):
        from itertools import combinations
        identities=[tls.certificate(p) for p in (self.a,self.b,self.c)]
        owners=[]
        # Distinct IPs reflect the actual private LAN device model; retain
        # simultaneous dials rather than serializing around the source cap.
        self.loopback.stop()
        distinct=patch.object(peer,"private_endpoint",side_effect=lambda address,network:address)
        distinct.start();self.addCleanup(distinct.stop)
        for i,root in enumerate((self.a,self.b,self.c)):
            trust=tls.Trust([row[3].read_text() for j,row in enumerate(identities) if i!=j])
            owners.append(self.manager(root,trust,descriptor(),address=f"127.0.0.{i+1}"))
        owners.sort(key=lambda x:x.identity[1])
        from services.world_store import WorldStore
        from test_shared_transfer_lab import data
        from services import shared_projection as projection
        stores=[WorldStore(self.root/("topology-world-"+str(i))) for i in range(3)]
        for store in stores: self.addCleanup(store.close)
        def advance(i,elapsed):
            store=stores[i]
            old=store.load()
            value=old["data"] if old else data(True)
            value["world"]["elapsed"]=elapsed
            value["world"]["creatures"][0]["pos"]={"$vec2":[600,250]}
            sid=store.save(value,expected_head=old["snapshotId"] if old else None)
            owners[i].server.update_projection(sid+1,projection.sample(value))
        def dial(low,high):
            address=low.server.listener.getsockname()[0]
            target=high.server.listener.getsockname()[0]
            low.connect_candidate(low.server,address,[{"address":target,"port":high.server.port}],time.monotonic())
        for i in range(3): advance(i,130+i)
        dial(owners[0],owners[1])
        self.wait_for(lambda:all(o.status()["members"]==1 and len(o.status().get("projections",[]))==1 for o in owners[:2]))
        original=[o.status()["topology"] for o in owners[:2]]
        self.assertEqual(original[0],original[1])
        before=[store.load() for store in stores]
        # A third actual peer joins after the original pair, not before.
        for low in reversed(owners[:2]): dial(low,owners[2])
        self.wait_for(lambda:all(o.status()["members"]==2 and len(o.status().get("projections",[]))==2 for o in owners))
        self.assertEqual([store.load() for store in stores],before)
        self.assertEqual([r["id"] for r in owners[0].status()["topology"]["regions"][:2]],[r["id"] for r in original[0]["regions"]])
        for i in range(3):advance(i,200+i)
        joined=[store.load() for store in stores]
        topologies=[o.status()["topology"] for o in owners]
        self.assertEqual(topologies,[topologies[0]]*3)
        ids=[r["id"] for r in topologies[0]["regions"]]
        self.assertEqual(len(set(ids)),3)
        self.assertEqual([r["peer"] for r in topologies[0]["regions"]],[o.identity[1] for o in owners])
        self.assertFalse(topologies[0]["ecologyWrites"])
        self.assertTrue(all(not e["migrationAllowed"] for e in topologies[0]["edges"]))
        owners[-1].close()
        self.wait_for(lambda:all(o.status()["members"]==1 for o in owners[:2]))
        for o in owners[:2]:
            after=o.status()["topology"]
            self.assertEqual([r["id"] for r in after["regions"]],ids[:2])
            self.assertNotEqual(after["revision"],topologies[0]["revision"])
        self.assertEqual([store.load() for store in stores],joined)
        for i in range(2): advance(i,300+i)
        for i in range(2):
            current=stores[i].load()
            self.assertEqual(current["data"]["world"]["elapsed"],300+i)
            self.assertEqual(current["data"]["world"]["creatures"][0]["uuid"],joined[i]["data"]["world"]["creatures"][0]["uuid"])
        self.assertEqual(stores[2].load(),joined[2])


    def test_unverified_source_flood_preserves_other_peer_admission(self):
        a,b=self.manager(self.a,self.at,descriptor()),self.manager(self.b,self.bt,descriptor())
        low,high=sorted((a,b),key=lambda x:x.identity[1])
        server=high.server
        attackers=[]
        try:
            # Distinct loopback source addresses exercise real TCP admission.
            # No certificate/identity is accepted from the idle flood source.
            for _ in range(24):
                raw=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
                raw.settimeout(.5)
                attackers.append(raw)
                raw.bind(("127.0.0.2",0))
                try: raw.connect(("127.0.0.1",server.port))
                except OSError: pass
            self.wait_for(lambda:server.source_counts.get("127.0.0.2",0)>0)
            with server.lock:
                self.assertLessEqual(server.source_counts.get("127.0.0.2",0),4)
                self.assertLessEqual(len(server.pending_sources),1)
                self.assertLessEqual(server.accept_count,4)
                self.assertEqual(len(server.sessions.rows),0)
            # Keep snapshot age independent of CI socket scheduling.
            low.server.update_projection(2,[])
            high.server.update_projection(2,[])
            low.connect_candidate(low.server,"127.0.0.1",[{"address":"127.0.0.1","port":server.port}],time.monotonic())
            self.wait_for(lambda:low.status()["members"]==high.status()["members"]==1)
            self.assertFalse(high.status()["ecologyWrites"])
            with server.lock:
                self.assertIn(low.identity[1],server.sessions.rows)
                self.assertLessEqual(server.accept_count,5)
        finally:
            for raw in attackers: raw.close()
        self.wait_for(lambda:"127.0.0.2" not in server.pending_sources)
        self.assertEqual(high.status()["members"],1)

    def test_model_mode_and_clock_mismatch_stays_observation_only(self):
        a=self.manager(self.a,self.at,descriptor())
        b=self.manager(self.b,self.bt,descriptor(engine="2.1",ledger="five",resourceDigest="b"*64,mode="pet",clockRatio=10))
        low,high=sorted((a,b),key=lambda x:x.identity[1])
        low.connect_candidate(low.server,"127.0.0.1",[{"address":"127.0.0.1","port":high.server.port}],time.monotonic())
        self.wait_for(lambda:low.status()["members"]==high.status()["members"]==1)
        for owner,remote in ((a,b),(b,a)):
            with owner.server.lock:
                row=owner.server.sessions.rows[remote.identity[1]]
                result=row["compatibility"]
                self.assertEqual(result["reason"],"restricted_compatibility")
                self.assertEqual(result["differences"],["engine","ledger","resourceDigest","mode","clockRatio"])
                self.assertTrue(result["petProtection"])
                self.assertFalse(result["ecologyWrites"])
            self.assertFalse(owner.status()["ecologyWrites"])


    def test_silent_tcp_partition_preserves_independent_world_saves_and_reconnects(self):
        import select
        from services.world_store import WorldStore
        from services import shared_projection as projection
        from test_shared_transfer_lab import data, UID
        # Shorter negotiated lease for CI; real TLS and heartbeat code.
        with patch.object(wire,"LEASE_SECONDS",3):
            a,b=self.manager(self.a,self.at,descriptor()),self.manager(self.b,self.bt,descriptor())
            low,high=sorted((a,b),key=lambda x:x.identity[1])
            stores=[WorldStore(self.root/"world-a"),WorldStore(self.root/"world-b")]
            for store in stores: self.addCleanup(store.close)
            initial=[data(True),data(False)]
            # Minimal migration fixture has no render coordinates by default.
            initial[0]["world"]["creatures"][0]["pos"]={"$vec2":[600,250]}
            for owner,store,snapshot in zip((low,high),stores,initial):
                first=store.save(snapshot)
                sid=store.save(snapshot,expected_head=first)
                owner.server.update_projection(sid,projection.sample(snapshot))
            proxy=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
            proxy.bind(("127.0.0.1",0));proxy.listen(1);proxy.settimeout(5)
            partition=threading.Event();done=threading.Event()
            errors=[]
            def bridge():
                try:
                    with proxy:
                        incoming,_=proxy.accept()
                        with incoming,socket.create_connection(("127.0.0.1",high.server.port),timeout=3) as outgoing:
                            while not done.is_set():
                                ready,_,_=select.select([incoming,outgoing],[],[],.05)
                                for src in ready:
                                    block=src.recv(65536)
                                    if not block: return
                                    if not partition.is_set():
                                        (outgoing if src is incoming else incoming).sendall(block)
                except OSError as exc:
                    if not done.is_set() and not partition.is_set(): errors.append(str(exc))
            port=proxy.getsockname()[1]
            worker=threading.Thread(target=bridge,daemon=True);worker.start()
            self.addCleanup(lambda:(done.set(),worker.join(6)))
            low.connect_candidate(low.server,"127.0.0.1",[{"address":"127.0.0.1","port":port}],time.monotonic())
            self.wait_for(lambda:low.status()["members"]==high.status()["members"]==1)
            self.wait_for(lambda:all(len(o.status().get("projections",[]))==1 for o in (low,high)))
            with low.server.lock: token=low.server.sessions.rows[high.identity[1]]["session"]
            self.assertEqual(high.status()["projections"][0]["rows"][0]["uuid"],UID)
            # Drop bytes silently, without actively shutting down either TLS peer.
            partition.set()
            heads=[]
            for owner,store in zip((low,high),stores):
                old=store.load();snapshot=old["data"];snapshot["world"]["elapsed"]+=1
                head=store.save(snapshot,expected_head=old["snapshotId"])
                heads.append(head)
                owner.server.update_projection(head,projection.sample(snapshot))
            self.wait_for(lambda:low.status()["state"]==high.status()["state"]=="independent")
            self.wait_for(lambda:all(not t.is_alive() for t in low.outbound.values()))
            for owner,store,head in zip((low,high),stores,heads):
                status=owner.status()
                self.assertEqual(status["members"],0)
                self.assertEqual(status.get("projections",[]),[])
                self.assertFalse(status["ecologyWrites"])
                self.assertEqual(store.load()["snapshotId"],head)
                self.assertEqual(len(store.load()["data"]["world"]["creatures"]),1 if owner is low else 0)
                old=store.load();snapshot=old["data"];snapshot["world"]["elapsed"]+=1
                new=store.save(snapshot,expected_head=head)
                owner.server.update_projection(new,projection.sample(snapshot))
            done.set();worker.join(5)
            self.assertFalse(errors,errors)
            # Reconnect directly; a new lease does not replay the old replica.
            low.outbound.clear()
            low.connect_candidate(low.server,"127.0.0.1",[{"address":"127.0.0.1","port":high.server.port}],time.monotonic())
            self.wait_for(lambda:low.status()["members"]==high.status()["members"]==1)
            self.wait_for(lambda:len(high.status().get("projections",[]))==1)
            with low.server.lock:
                self.assertNotEqual(low.server.sessions.rows[high.identity[1]]["session"],token)
            self.assertEqual(high.status()["projections"][0]["rows"][0]["uuid"],UID)
            self.assertEqual(stores[0].load()["data"]["world"]["creatures"][0]["uuid"],UID)
            self.assertEqual(stores[1].load()["data"]["world"]["creatures"],[])
