"""Standalone shared-ocean guest probe. Explicit private subnet and pins only.
Not started by the aquarium supervisor. No ecology, phone control or DB access."""
import argparse
import ipaddress
import json
import socket
import sqlite3
import ssl
import subprocess
import secrets
import threading
import time
from pathlib import Path
from . import shared_contract as w, shared_tls as tls, shared_discovery as dns, shared_session as session, shared_projection as projection
from .capacity_contract import PROFILE_LIMITS

class LockedAdmission:
    def __init__(self):
        self.gate=w.Admission();self.lock=threading.Lock()
    def issue(self,peer):
        with self.lock: return self.gate.issue(peer)
    def allow(self,peer):
        with self.lock: return self.gate.allow(peer)
    def consume(self,peer,nonce):
        with self.lock: return self.gate.consume(peer,nonce)

def private_endpoint(address,network):
    ip=ipaddress.IPv4Address(address)
    if not dns.private_ipv4(address) or ip not in network or ip in (network.network_address,network.broadcast_address):
        raise ValueError("shared endpoint outside configured LAN")
    return str(ip)

def exchange(sock,local,limit,initiator):
    message={"kind":"descriptor","value":local}
    if initiator: tls.send(sock,message,limit)
    remote=tls.receive(sock,limit)
    if set(remote)!={"kind","value"} or remote["kind"]!="descriptor": raise ValueError("shared descriptor envelope")
    other=session.descriptor(remote["value"])
    result=session.compatibility(local,other)
    if not initiator: tls.send(sock,message,limit)
    if not result["allowed"]: raise ValueError(result["reason"])
    return other

def exchange_roster(sock,local,limit,initiator):
    """Exchange roster evidence only inside the negotiated pinned TLS session.

    This is a peer assertion of its configured trust roster, not enrollment
    or a quorum certificate. A disagreement still permits observation.
    """
    if not w.hex64(local): raise ValueError("shared local roster digest")
    message={"kind":"topology_roster","digest":local}
    if initiator: tls.send(sock,message,limit)
    remote=tls.receive(sock,limit)
    if set(remote)!={"kind","digest"} or remote["kind"]!="topology_roster" or not w.hex64(remote["digest"]):
        raise ValueError("shared topology roster envelope")
    if not initiator: tls.send(sock,message,limit)
    return remote["digest"]


def exchange_tile_revision(sock,revision,limit,initiator):
    if not w.hex64(revision): raise ValueError("display tile local revision")
    message={"kind":"display_tile_revision","revision":revision}
    if initiator: tls.send(sock,message,limit)
    remote=tls.receive(sock,limit)
    if set(remote)!={"kind","revision"} or remote["kind"]!="display_tile_revision" or not w.hex64(remote["revision"]):
        raise ValueError("display tile remote revision")
    if not initiator: tls.send(sock,message,limit)
    return remote["revision"]


def exchange_mesh(sock,digest,limit,initiator):
    if not w.hex64(digest): raise ValueError("shared local mesh generation")
    message={"kind":"mesh_generation","digest":digest}
    if initiator: tls.send(sock,message,limit)
    remote=tls.receive(sock,limit)
    if set(remote)!={"kind","digest"} or remote["kind"]!="mesh_generation" or not w.hex64(remote["digest"]):
        raise ValueError("shared remote mesh generation")
    if not initiator: tls.send(sock,message,limit)
    return remote["digest"]


class Server:
    def __init__(self,root,trust,address,network,descriptor,port=0,ordered=False,projection_enabled=False,policy_guard=None,roster_enabled=False,receipt_scope=None,tile_revision=None,mesh_digest=None,membership_scope=None,membership_epoch=None,contact_scope=None,projection_capacity=None):
        self.policy_guard=policy_guard
        self.receipt_scope=receipt_scope
        self.membership_scope=membership_scope
        self.contact_scope=contact_scope
        if membership_epoch is not None and not w.hex64(membership_epoch): raise ValueError("shared configured membership epoch")
        self.membership_epoch=membership_epoch
        if tile_revision is not None and (not roster_enabled or not w.hex64(tile_revision)): raise ValueError("display tile revision")
        self.tile_revision=tile_revision
        if mesh_digest is not None and (not roster_enabled or not w.hex64(mesh_digest)): raise ValueError("shared mesh generation")
        self.mesh_digest=mesh_digest
        if projection_capacity is not None and (type(projection_capacity) is not int or projection_capacity not in PROFILE_LIMITS.values()):
            raise ValueError("shared projection capacity")
        self.projection_capacity=projection_capacity
        self.network=network;self.descriptor=session.descriptor(descriptor);self.ordered=ordered;self.projection_enabled=projection_enabled
        self.activation=secrets.token_hex(32);self.local_frame=None;self.local_deadline=0
        self.context,self.identity=tls.context(root,trust,True);self.trust=trust
        protocols=[]
        if receipt_scope is not None:
            from .shared_escrow_recovery import RECEIPT_ALPN
            protocols.append(RECEIPT_ALPN)
        if membership_scope is not None:
            from .shared_membership_exchange import ALPN
            protocols.append(ALPN)
        if contact_scope is not None:
            from .shared_contact_link import PROTOCOLS as CONTACT_PROTOCOLS
            protocols.extend(CONTACT_PROTOCOLS)
        if protocols: self.context.set_alpn_protocols(protocols)
        self.roster=w.roster_digest({self.identity[1],*trust.pins}) if roster_enabled else None
        self.gate=LockedAdmission();self.sessions=session.Sessions();self.lock=threading.Lock()
        self.stop=threading.Event();self.slots=threading.BoundedSemaphore(w.MAX_PEERS+(1 if receipt_scope is not None else 0)+(1 if membership_scope is not None else 0)+(1 if contact_scope is not None else 0))
        self.sockets=set();self.workers=set()
        self.listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        self.listener.bind((private_endpoint(address,network),port));self.listener.listen(w.MAX_PEERS)
        self.listener.settimeout(.5);self.port=self.listener.getsockname()[1]
        self.accept_window=time.monotonic();self.accept_count=0
        self.source_counts={};self.pending_sources=set()
    def require_policy(self):
        if self.stop.is_set() or (self.policy_guard is not None and not self.policy_guard()):
            raise ValueError("shared trust policy changed")
    def update_projection(self,sid,rows,capacity=None):
        # Standalone probes created before persisted world profiles existed
        # retain the launch-safe runtime default. Managed autonomous sessions
        # always install ``projection_capacity`` from the committed world.
        effective=(self.projection_capacity if self.projection_capacity is not None
                   else projection.runtime_limit()) if capacity is None else capacity
        if type(effective) is not int or effective not in PROFILE_LIMITS.values():
            raise ValueError("shared projection capacity")
        if self.projection_capacity is not None and capacity is not None and capacity!=self.projection_capacity:
            raise ValueError("shared projection capacity changed")
        frame=projection.validate({"owner":self.identity[1],"activation":self.activation,"revision":sid,
            "capacity":effective,"rows":rows},self.identity[1],projection.PER_PEER)
        with self.lock:
            if self.stop.is_set(): raise ValueError("shared stopped")
            old=self.local_frame
            if old and (sid<old["revision"] or (sid==old["revision"] and frame!=old)): raise ValueError("shared local revision regressed")
            self.local_frame=frame;self.local_deadline=time.monotonic()+8
    def topology_view(self):
        """Caller holds server lock. Local observed component, not a vote granting ownership."""
        self.sessions.expire()
        return sorted({self.identity[1],*(p for p,r in self.sessions.rows.items()
            if r.get("topologyRoster")==self.roster and r.get("authenticatedAddress")
            and not r["compatibility"]["differences"] and not r["compatibility"]["petProtection"])})
    def accept_topology_view(self,peer,value):
        # Authentication and sequence checks precede this method.
        if (not isinstance(value,list) or not 1<=len(value)<=w.MAX_PEERS+1
                or not all(w.hex64(p) for p in value) or value!=sorted(set(value))
                or peer not in value):
            raise ValueError("shared live topology view")
        # Differing approved rosters are observation-only, not write authority.
        row=self.sessions.rows[peer]
        if row.get("topologyRoster")==self.roster and not set(value)<={self.identity[1],*self.trust.pins}:
            raise ValueError("shared topology view outside approved roster")
        row["topologyView"]=list(value);row["topologyViewDeadline"]=time.monotonic()+5
    def round_report(self):
        """Direct, fresh majority-component term evidence; caller holds lock."""
        members=self.topology_view()
        local={"epoch":self.sessions.epoch,"revision":self.sessions.revision}
        result={**local,"digest":None,"term":0,"voteDigest":None,"membershipEpoch":None}
        if self.mesh_digest is None: return result
        approved={self.identity[1],*self.trust.pins}
        from . import shared_term_journal as journal
        root=Path(self.identity[0]).parent
        from . import shared_membership
        try:
            epoch=shared_membership.active_epoch(root,self.identity[1],approved)
            if self.membership_epoch is not None and epoch!=self.membership_epoch: return result
            result["membershipEpoch"]=epoch
            retained=journal.read(root,self.identity[1],approved)
            activated=journal.activated(root,self.identity[1],approved,epoch)
        except (OSError,ValueError,TypeError,KeyError,AttributeError): return result
        if retained is not None:
            result.update(term=retained["term"],voteDigest=retained["digest"])
        # Minority components remain independently alive but cannot obtain
        # new group write authority under the same fixed approved roster.
        if not w.has_quorum(approved,members): return result
        if not activated and set(members)!=approved: return result
        generations={self.identity[1]:local}
        reports={}
        now=time.monotonic()
        for member in members:
            if member==self.identity[1]: continue
            row=self.sessions.rows[member]
            report=row.get("topologyRound")
            if (w.ACTIVATION_CAP not in row["agreed"]["capabilities"]
                    or row.get("meshGeneration")!=self.mesh_digest
                    or row.get("topologyView")!=members
                    or now>=row.get("topologyViewDeadline",0)
                    or report is None or report.get("membershipEpoch")!=epoch or now>=row.get("topologyRoundDeadline",0)):
                return result
            reports[member]=report
            generations[member]={"epoch":report["epoch"],"revision":report["revision"]}
        agreed=w.topology_round(self.roster,self.mesh_digest,generations,membership_epoch=epoch)
        coordinator=agreed["coordinator"]
        try:
            if coordinator==self.identity[1]:
                term=journal.candidate_term(retained,list(reports.values()),agreed["digest"])
            else:
                leader=reports[coordinator]
                if leader["digest"]!=agreed["digest"]: return result
                term=leader["term"]
                if any(r["term"]>term or (r["term"]==term and r["voteDigest"]!=agreed["digest"])
                       for r in reports.values()):
                    return result
            record=journal.vote(root,self.identity[1],approved,self.mesh_digest,generations,term)
            journal.grant(root,self.identity[1],approved,record)
            if not activated and all(r["digest"]==record["digest"] and r["term"]==record["term"] for r in reports.values()):
                # Preliminary full-cohort term echoes are necessary to
                # converge. They are not published as local debit authority.
                if all(time.monotonic()<min(self.sessions.rows[member]["deadline"],self.sessions.rows[member]["topologyRoundDeadline"],self.sessions.rows[member]["topologyViewDeadline"]) for member in reports):
                    journal.activate_cohort(root,self.identity[1],approved,record,reports)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            return result
        if record.get("membershipEpoch")!=epoch or record["digest"]!=agreed["digest"]: return result
        return {**local,"digest":record["digest"],"term":record["term"],"voteDigest":record["digest"],"membershipEpoch":epoch}

    def activated_round(self):
        """Only the local private debit mailbox requires completed cohort
        activation; preliminary authenticated heartbeat echoes remain live."""
        report=self.round_report()
        if report["digest"] is None: return None
        from . import shared_term_journal as journal
        try:
            if journal.activated(Path(self.identity[0]).parent,self.identity[1],
                                 {self.identity[1],*self.trust.pins},report["membershipEpoch"]):
                return report
        except (OSError,ValueError,TypeError,KeyError): pass
        return None

    def accept_round_report(self,peer,packet,expected):
        value,remote_challenge,deadline=w.read_round_exchange(packet,expected)
        if "membershipEpoch" not in value: raise ValueError("shared membership epoch missing")
        row=self.sessions.rows[peer]
        old=row.get("topologyRound")
        if old is not None and old.get("membershipEpoch")==value["membershipEpoch"] and (old["epoch"]!=value["epoch"] or old["revision"]>value["revision"]
                or old["term"]>value["term"] or (old["term"]==value["term"] and old["voteDigest"]!=value["voteDigest"])):
            raise ValueError("shared term report regressed")
        row["topologyRound"]=value
        row["topologyRoundDeadline"]=deadline
        return remote_challenge

    def frame_for(self,agreed):
        # Called under the server lock; no database access on the TLS thread.
        if self.local_frame is None or time.monotonic()>=self.local_deadline: raise ValueError("shared local projection stale")
        return {**self.local_frame,"rows":self.local_frame["rows"][:agreed["maxVisitors"]]}
    def worker(self,raw,source=None):
        peer=token=None;secured=None
        try:
            raw.settimeout(3)
            secured=self.context.wrap_socket(raw,server_side=True,do_handshake_on_connect=False)
            with self.lock:
                self.sockets.discard(raw);self.sockets.add(secured)
            if self.stop.is_set(): return
            self.require_policy()
            secured.do_handshake()
            self.require_policy()
            # TLS has already verified certificate possession and the CA pin.
            # Drop reverse-direction and already-connected peers before
            # spending single-use application challenge/rate-limit capacity.
            identified,remote_pub=self.trust.identify(secured.getpeercert(binary_form=True))
            if self.contact_scope is not None:
                from . import shared_contact_link as contact
                if secured.selected_alpn_protocol() in contact.PROTOCOLS:
                    key,owner,pub=self.identity
                    if identified==owner: raise ValueError("shared contact self peer")
                    contact.reply(self.contact_scope,secured,self.identity,identified,{owner:pub,identified:remote_pub},
                        lambda:not self.stop.is_set() and (self.policy_guard is None or self.policy_guard()))
                    return
            if self.membership_scope is not None:
                from . import shared_membership_exchange as membership_exchange
                if secured.selected_alpn_protocol()==membership_exchange.ALPN:
                    if identified==self.identity[1]: raise ValueError("shared membership self peer")
                    master,policy=self.membership_scope
                    membership_exchange.reply(secured,master,policy,self.identity,{self.identity[1],*self.trust.pins},
                        lambda:not self.stop.is_set() and (self.policy_guard is None or self.policy_guard()))
                    return
            if self.receipt_scope is not None:
                from . import shared_escrow_recovery as recovery
                if secured.selected_alpn_protocol()==recovery.RECEIPT_ALPN:
                    key,owner,pub=self.identity
                    if identified==owner: raise ValueError("shared receipt self peer")
                    master,scope=self.receipt_scope
                    recovery.receipt_reply(master,scope,key,owner,identified,{owner:pub,identified:remote_pub},secured,
                        lambda:not self.stop.is_set() and (self.policy_guard is None or self.policy_guard()))
                    return
            if identified==self.identity[1] or (self.ordered and identified>=self.identity[1]):
                raise ValueError("shared connection direction")
            with self.lock:
                self.sessions.expire()
                if self.stop.is_set() or identified in self.sessions.rows:
                    return
            proof=tls.handshake(secured,self.identity,self.trust,self.gate,initiator=False,enabled=True,local_offer=w.offer(self.projection_enabled,delta=True,roster=self.roster is not None,tile=self.tile_revision is not None,view=self.roster is not None,mesh=self.mesh_digest is not None,activation=self.mesh_digest is not None))
            peer=proof["peer"];limit=proof["agreed"]["maxFrameBytes"];lease=proof["agreed"]["leaseSeconds"]
            if self.ordered and peer>=self.identity[1]: raise ValueError("shared connection direction")
            remote=exchange(secured,self.descriptor,limit,False)
            roster=exchange_roster(secured,self.roster,limit,False) if w.ROSTER_CAP in proof["agreed"]["capabilities"] else None
            tile=exchange_tile_revision(secured,self.tile_revision,limit,False) if w.TILE_CAP in proof["agreed"]["capabilities"] else None
            mesh=exchange_mesh(secured,self.mesh_digest,limit,False) if w.MESH_CAP in proof["agreed"]["capabilities"] else None
            with self.lock:
                if self.stop.is_set(): return
                self.require_policy()
                token=self.sessions.admit(proof,self.descriptor,remote)
                if roster is not None: self.sessions.rows[peer]["topologyRoster"]=roster
                if tile is not None: self.sessions.rows[peer]["tileRevision"]=tile
                if mesh is not None: self.sessions.rows[peer]["meshGeneration"]=mesh
                if source is not None:
                    # Local socket address, not peer-advertised metadata.
                    self.sessions.rows[peer]["authenticatedAddress"]=private_endpoint(secured.getpeername()[0],self.network)
                    self.pending_sources.discard(source);source=None
            self.require_policy()
            tls.send(secured,{"kind":"ready","session":token,"lease":lease,"ecologyWrites":False},limit)
            projection_enabled=w.PROJECTION_CAP in proof["agreed"]["capabilities"]
            view_enabled=w.VIEW_CAP in proof["agreed"]["capabilities"]
            round_enabled=w.ACTIVATION_CAP in proof["agreed"]["capabilities"]
            last_heartbeat=None;last_sent=None;round_expected=None
            while not self.stop.is_set():
                self.require_policy()
                msg=tls.receive(secured,limit,timeout=lease)
                self.require_policy()
                fields={"kind","session","sequence"}
                if projection_enabled and msg.get("kind")=="heartbeat": fields.add("projection")
                if view_enabled and msg.get("kind")=="heartbeat": fields.add("topologyView")
                if round_enabled and msg.get("kind")=="heartbeat": fields.add("topologyRound")
                if set(msg)!=fields or msg["kind"] not in ("heartbeat","leave") or msg["session"]!=token: raise ValueError("shared message rejected")
                now=time.monotonic()
                if msg["kind"]=="heartbeat" and last_heartbeat is not None and now-last_heartbeat<0.2: raise ValueError("shared heartbeat rate")
                last_heartbeat=now
                with self.lock:
                    accepted=self.sessions.heartbeat(peer,token,msg["sequence"])
                    if not accepted: raise ValueError("shared sequence rejected")
                    ack={"kind":"ack","sequence":msg["sequence"]}
                    if view_enabled and msg["kind"]=="heartbeat":
                        self.accept_topology_view(peer,msg["topologyView"])
                        ack["topologyView"]=self.topology_view()
                    if round_enabled and msg["kind"]=="heartbeat":
                        echo=self.accept_round_report(peer,msg["topologyRound"],round_expected)
                        ack["topologyRound"],round_expected=w.round_exchange(self.round_report(),echo)
                    if projection_enabled and msg["kind"]=="heartbeat":
                        projection.accept(self.sessions.rows[peer],msg["projection"],peer,time.monotonic())
                        full=self.frame_for(proof["agreed"])
                        ack["projection"]=projection.encode(full,last_sent,proof["agreed"])
                self.require_policy()
                tls.send(secured,ack,limit)
                if projection_enabled and msg["kind"]=="heartbeat": last_sent=full
                if msg["kind"]=="leave": break
        except (OSError,ValueError,EOFError,TypeError,KeyError,RecursionError,sqlite3.Error): pass
        finally:
            with self.lock:
                if peer and token: self.sessions.remove(peer,token)
                self.sockets.discard(raw)
                if secured is not None: self.sockets.discard(secured)
                self.workers.discard(threading.current_thread())
                if source is not None: self.pending_sources.discard(source)
            if secured is not None: secured.close()
            raw.close();self.slots.release()
    def serve(self,advertise=False):
        publisher=dns.Publisher(self.port) if advertise else None
        try:
            while not self.stop.is_set():
                if publisher is not None: publisher.tick()
                try: raw,addr=self.listener.accept()
                except socket.timeout: continue
                except OSError:
                    if self.stop.is_set(): break
                    raise
                now=time.monotonic()
                if now-self.accept_window>=10:
                    self.accept_window=now;self.accept_count=0;self.source_counts.clear()
                try: private_endpoint(addr[0],self.network)
                except ValueError: raw.close();continue
                source=addr[0]
                with self.lock:
                    if self.stop.is_set():
                        raw.close();break
                    # Do not spend global handshake quota on rejected traffic.
                    # A single unauthenticated LAN address can hold only one
                    # pending handshake and start at most four per window.
                    if (source in self.pending_sources or self.source_counts.get(source,0)>=4
                            or self.accept_count>=16 or not self.slots.acquire(False)):
                        raw.close();continue
                    self.accept_count+=1
                    self.source_counts[source]=self.source_counts.get(source,0)+1
                    self.pending_sources.add(source)
                    self.sockets.add(raw)
                    worker=threading.Thread(target=self.worker,args=(raw,source),daemon=True)
                    self.workers.add(worker)
                    try: worker.start()
                    except RuntimeError:
                        self.workers.discard(worker);self.sockets.discard(raw);self.pending_sources.discard(source)
                        raw.close();self.slots.release()
        finally:
            self.close()
            if publisher is not None: publisher.close()
    def close(self):
        self.stop.set();self.listener.close()
        with self.lock:
            for sock in list(self.sockets):
                try: sock.shutdown(socket.SHUT_RDWR)
                except OSError: pass
                sock.close()
            workers=list(self.workers)
            self.sessions.clear()
        deadline=time.monotonic()+3
        for worker in workers:
            if worker is not threading.current_thread(): worker.join(timeout=max(0,deadline-time.monotonic()))

def probe(root,trust,address,network,port,descriptor,beats=3):
    if type(beats) is not int or not 0<=beats<=60: raise ValueError("shared probe count")
    ctx,local=tls.context(root,trust,False)
    gate=w.Admission()
    with socket.create_connection((private_endpoint(address,network),port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            proof=tls.handshake(sock,local,trust,gate,initiator=True,enabled=True)
            limit=proof["agreed"]["maxFrameBytes"]
            other=exchange(sock,session.descriptor(descriptor),limit,True)
            ready=tls.receive(sock,limit)
            if set(ready)!={"kind","session","lease","ecologyWrites"} or ready["kind"]!="ready" or not w.hex64(ready["session"]) or ready["lease"]!=proof["agreed"]["leaseSeconds"] or ready["ecologyWrites"] is not False:
                raise ValueError("shared ready")
            for seq in range(1,beats+2):
                tls.send(sock,{"kind":"heartbeat" if seq<=beats else "leave","session":ready["session"],"sequence":seq},limit)
                if tls.receive(sock,limit)!={"kind":"ack","sequence":seq}: raise ValueError("shared ack")
                if seq<=beats: time.sleep(min(1,ready["lease"]/3))
            return {"authenticated":True,"compatibility":session.compatibility(descriptor,other),"heartbeats":beats,"ecologyWrites":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    sub=p.add_subparsers(dest="op",required=True)
    sub.add_parser("identity")
    for op in ("serve","probe","discover"):
        q=sub.add_parser(op);q.add_argument("--network",required=True)
        if op!="discover":
            q.add_argument("--cert",action="append",type=Path,required=True)
            q.add_argument("--address",required=True);q.add_argument("--port",type=int,default=0)
            q.add_argument("--descriptor",type=Path,required=True)
            if op=="serve": q.add_argument("--advertise",action="store_true")
    args=p.parse_args()
    if args.op=="identity":
        _,peer,_,cert,_=tls.certificate(args.root)
        print(json.dumps({"peer":peer,"certificate":str(cert)}));return
    net=ipaddress.IPv4Network(args.network,strict=True)
    if args.op=="discover": print(json.dumps(dns.browse(net)));return
    trust=tls.Trust([x.read_text() for x in args.cert])
    desc=session.descriptor(json.loads(args.descriptor.read_text()))
    if args.op=="probe":
        print(json.dumps(probe(args.root,trust,args.address,net,args.port,desc)));return
    server=Server(args.root,trust,args.address,net,desc,args.port)
    print(json.dumps({"port":server.port,"ecologyWrites":False}),flush=True)
    try: server.serve(args.advertise)
    except KeyboardInterrupt: server.close()

if __name__=="__main__": main()
