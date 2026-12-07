"""Experimental autonomous shared observation sessions, without phone involvement.
Explicitly configured trusted certificates and a private LAN are required.
No automatic production supervisor installation and no ecological writes."""
import argparse
import ipaddress
import json
import os
import stat
import socket
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from . import shared_contract as w, shared_tls as tls, shared_discovery as dns
from . import shared_runtime as runtime, shared_peer as peer, shared_session as session, shared_projection as projection
from .neonpack import strict_json
from . import shared_status as status_ipc, shared_events, shared_control, shared_closure46

def read_policy(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size>32768:
            raise ValueError("shared policy permissions/size")
        raw=f.read(32769)
    if len(raw)>32768: raise ValueError("shared policy size")
    value=strict_json(raw)
    if not isinstance(value,dict) or set(value)!={"enabled","address","network","port","certificates"} or type(value["enabled"]) is not bool:
        raise ValueError("shared policy")
    net=ipaddress.IPv4Network(value["network"],strict=True)
    if not dns.private_ipv4(str(net.network_address)) or not dns.private_ipv4(str(net.broadcast_address)): raise ValueError("shared private LAN")
    address=peer.private_endpoint(value["address"],net)
    port=value["port"]
    certs=value["certificates"]
    if type(port) is not int or not 1<=port<=65535 or not isinstance(certs,list) or not (1 if value["enabled"] else 0)<=len(certs)<=w.MAX_PEERS or any(not isinstance(x,str) or len(x)>8192 for x in certs):
        raise ValueError("shared policy limits")
    return value,address,net

class Auto:
    def __init__(self,root,policy,master,repo):
        self.root=Path(root);self.policy=Path(policy);self.master=Path(master);self.repo=Path(repo)
        self.server=None;self.listener=None;self.outbound={};self.context=None
        self.fence=None;self.next_scan=0;self.cooldown={};self.cursor=0
        # Only one browse thread, including across policy/world changes.
        self.scan=None
        self.receipt_worker=None;self.receipt_cursor=0;self.next_receipt=0.0
        self.receipt_cursors={};self.resource_receipt_cursors={};self.receipt_runtime=None
        self.receipt_turn=0
        self.opening_control=None
        self.tile_revision=None
        self.membership_worker=None;self.membership_cursor=0;self.next_membership=0.0
        self.contact_worker=None;self.contact_cursor=0;self.next_contact=0.0
    def close(self):
        server=self.server
        self.server=None;self.fence=None;self.cooldown.clear()
        self.receipt_cursors={};self.resource_receipt_cursors={}
        if server is not None: server.close()
        deadline=time.monotonic()+6
        for worker in [self.listener,*self.outbound.values(),self.receipt_worker,self.membership_worker,self.contact_worker]:
            if worker is not None: worker.join(timeout=max(0,deadline-time.monotonic()))
        self.listener=None;self.outbound={};self.next_scan=0
    def policy_matches(self,expected):
        if not shared_control.managed_runtime_allowed(os.environ): return False
        if self.opening_control is not None and not shared_control.revision_allowed(self.master,self.opening_control): return False
        try:
            current,_,_=read_policy(self.policy)
            return current["enabled"] and current==expected
        except (OSError,ValueError,TypeError,KeyError,RecursionError):
            return False
    def open(self,policy,address,net,committed):
        trust=tls.Trust(policy["certificates"])
        self.context,self.identity=tls.context(self.root,trust,False)
        receipt_scope=(self.master,committed["scope"]) if os.getenv("NEONOCEAN_SHARED_V2_OBSERVATION")=="1" else None
        mesh=None
        config=os.getenv("NEONOCEAN_SHARED_OBSERVATION_DELIVERY_CONFIG")
        if config:
            from .shared_v2_frame import read_private
            try:
                delivery=read_private(Path(config),32768)
                roster=w.roster_digest({self.identity[1],*trust.pins})
                if delivery.get("topologyRoster")==roster and delivery.get("topologyMesh")==w.mesh_digest(roster):
                    from deployment.shared_combined_delivery import validate_mesh_lanes
                    validate_mesh_lanes(delivery,self.identity[1],trust.pins,Path(config),policy=policy)
                    mesh=delivery["topologyMesh"]
            except (OSError,ValueError,KeyError,TypeError,AttributeError): pass
        from .shared_contact_link import Context as ContactContext
        frame_config=os.getenv("NEONOCEAN_SHARED_RECEIPT_FRAME_CONFIG")
        epoch=os.getenv("NEONOCEAN_SHARED_MEMBERSHIP_EPOCH")
        contact_scope=(ContactContext(self.master,committed["scope"],self.policy,self.repo,self.receipt_runtime,frame_config,config,epoch)
                       if receipt_scope is not None and self.receipt_runtime is not None and frame_config and config and epoch else None)
        self.server=peer.Server(self.root,trust,address,net,committed["descriptor"],policy["port"],ordered=True,projection_enabled=True,
                                policy_guard=lambda:self.policy_matches(policy),roster_enabled=True,receipt_scope=receipt_scope,tile_revision=self.tile_revision,mesh_digest=mesh,membership_scope=(self.master,self.policy),
                                membership_epoch=os.getenv("NEONOCEAN_SHARED_MEMBERSHIP_EPOCH"),contact_scope=contact_scope,
                                projection_capacity=committed["projectionCapacity"])
        self.server.update_projection(committed["snapshotId"],committed["projectionRows"],committed["projectionCapacity"])
        server=self.server
        self.listener=threading.Thread(target=server.serve,kwargs={"advertise":True},daemon=True)
        self.listener.start()
    def connect(self,server,ctx,identity,address,port):
        raw=secured=None;remote_id=local_token=None
        if not server.slots.acquire(False): return
        try:
            raw=socket.socket(socket.AF_INET,socket.SOCK_STREAM);raw.settimeout(3)
            raw.bind((server.listener.getsockname()[0],0))
            with server.lock:
                if server.stop.is_set(): return
                server.sockets.add(raw)
            raw.connect((peer.private_endpoint(address,server.network),port))
            secured=ctx.wrap_socket(raw,server_hostname=None,do_handshake_on_connect=False)
            with server.lock:
                server.sockets.discard(raw);server.sockets.add(secured)
                if server.stop.is_set(): return
            server.require_policy()
            secured.do_handshake()
            server.require_policy()
            remote_id,_=server.trust.identify(secured.getpeercert(binary_form=True))
            if identity[1]>=remote_id: return
            with server.lock:
                server.sessions.expire()
                if remote_id in server.sessions.rows: return
            proof=tls.handshake(secured,identity,server.trust,server.gate,initiator=True,enabled=True,local_offer=w.offer(server.projection_enabled,delta=True,roster=server.roster is not None,tile=server.tile_revision is not None,view=server.roster is not None,mesh=server.mesh_digest is not None,activation=server.mesh_digest is not None))
            limit=proof["agreed"]["maxFrameBytes"]
            other=peer.exchange(secured,server.descriptor,limit,True)
            roster=peer.exchange_roster(secured,server.roster,limit,True) if w.ROSTER_CAP in proof["agreed"]["capabilities"] else None
            tile=peer.exchange_tile_revision(secured,server.tile_revision,limit,True) if w.TILE_CAP in proof["agreed"]["capabilities"] else None
            mesh=peer.exchange_mesh(secured,server.mesh_digest,limit,True) if w.MESH_CAP in proof["agreed"]["capabilities"] else None
            ready=tls.receive(secured,limit)
            if set(ready)!={"kind","session","lease","ecologyWrites"} or ready["kind"]!="ready" or not w.hex64(ready["session"]) or ready["lease"]!=proof["agreed"]["leaseSeconds"] or ready["ecologyWrites"] is not False:
                raise ValueError("shared ready")
            with server.lock:
                if server.stop.is_set(): return
                server.require_policy()
                local_token=server.sessions.admit(proof,server.descriptor,other)
                if roster is not None: server.sessions.rows[remote_id]["topologyRoster"]=roster
                if tile is not None: server.sessions.rows[remote_id]["tileRevision"]=tile
                if mesh is not None: server.sessions.rows[remote_id]["meshGeneration"]=mesh
                server.sessions.rows[remote_id]["authenticatedAddress"]=peer.private_endpoint(secured.getpeername()[0],server.network)
            seq=0;last_sent=None;round_echo=None
            view_enabled=w.VIEW_CAP in proof["agreed"]["capabilities"]
            round_enabled=w.ACTIVATION_CAP in proof["agreed"]["capabilities"]
            while not server.stop.is_set():
                seq+=1
                msg={"kind":"heartbeat","session":ready["session"],"sequence":seq}
                extended=w.PROJECTION_CAP in proof["agreed"]["capabilities"]
                if extended:
                    with server.lock: full=server.frame_for(proof["agreed"])
                    msg["projection"]=projection.encode(full,last_sent,proof["agreed"])
                if view_enabled:
                    with server.lock: msg["topologyView"]=server.topology_view()
                if round_enabled:
                    with server.lock:
                        msg["topologyRound"],round_expected=w.round_exchange(server.round_report(),round_echo)
                server.require_policy()
                tls.send(secured,msg,limit)
                if extended: last_sent=full
                ack=tls.receive(secured,limit)
                server.require_policy()
                fields={"kind","sequence","projection"} if extended else {"kind","sequence"}
                if view_enabled: fields.add("topologyView")
                if round_enabled: fields.add("topologyRound")
                if set(ack)!=fields or ack["kind"]!="ack" or type(ack["sequence"]) is not int or ack["sequence"]!=seq: raise ValueError("shared ack")
                with server.lock:
                    if not server.sessions.heartbeat(remote_id,local_token,seq): return
                    if extended: projection.accept(server.sessions.rows[remote_id],ack["projection"],remote_id,time.monotonic())
                    if view_enabled: server.accept_topology_view(remote_id,ack["topologyView"])
                    if round_enabled: round_echo=server.accept_round_report(remote_id,ack["topologyRound"],round_expected)
                if server.stop.wait(min(3,ready["lease"]/3)): return
        except (ValueError,OSError,EOFError,TypeError,KeyError,RecursionError): pass
        finally:
            with server.lock:
                if remote_id and local_token: server.sessions.remove(remote_id,local_token)
                server.sockets.discard(raw);server.sockets.discard(secured)
            if secured is not None: secured.close()
            if raw is not None: raw.close()
            server.slots.release()
    def tick(self):
        try:
            if not shared_control.managed_runtime_allowed(os.environ):
                self.close();return
            cfg,address,net=read_policy(self.policy)
            if not cfg["enabled"]:
                self.close();return
            # Revoke old trust before any potentially slow world-store read.
            if self.server is not None and (self.fence is None or cfg!=self.fence[0]):
                self.close()
            # Only managed auto-network provisioning writes this binding.
            # Never keep publishing an observation lease on a lost endpoint.
            from .shared_network_rebind import binding_path, configured_available
            if binding_path(self.policy).exists() or binding_path(self.policy).is_symlink():
                if not configured_available(self.policy,cfg):
                    self.close();return
            committed=runtime.active(self.master,self.repo,allow_v2=os.getenv("NEONOCEAN_SHARED_V2_OBSERVATION")=="1",
                                     allow_settled=os.getenv("NEONOCEAN_SHARED_SETTLED_OBSERVATION")=="1")
            if not self.policy_matches(cfg):
                self.close();return
            # Snapshot ID changes on every save; only scope and descriptor
            # changes invalidate the session, not normal simulation progress.
            fence=(cfg,committed["scope"],committed["descriptor"])
            if self.fence!=fence or self.listener is None or not self.listener.is_alive():
                self.close();self.open(cfg,address,net,committed);self.fence=fence
            else:
                self.server.update_projection(committed["snapshotId"],committed["projectionRows"],committed["projectionCapacity"])
            now=time.monotonic()
            self.reap_outbound()
            self.scan_tick(address,net,now)
        except (ValueError,OSError,sqlite3.Error,TypeError,KeyError,AttributeError,OverflowError,RecursionError,subprocess.SubprocessError):
            self.close()
    def scan_tick(self,address,net,now):
        # DNS discovery must not delay the local projection/mailbox cadence.
        # The worker only writes its private result list. All connection and
        # session decisions remain on this manager thread.
        server=self.server
        if server is None or server.stop.is_set(): return
        if self.scan is not None:
            worker,origin,started,result=self.scan
            if worker.is_alive(): return
            worker.join(timeout=0)
            self.scan=None
            # Never use a previous world/policy's scan or an old result.
            if origin is server and 0<=now-started<=8:
                if len(self.outbound)<w.MAX_PEERS:
                    self.connect_candidate(server,address,result,now)
                self.recover_candidate(server,address,result,now)
                self.membership_candidate(server,address,result,now)
                self.contact_candidate(server,address,result,now)
        if now<self.next_scan or (len(self.outbound)>=w.MAX_PEERS and getattr(server,"receipt_scope",None) is None and getattr(server,"membership_scope",None) is None): return
        self.next_scan=now+5
        result=[]
        def browse():
            try: result.extend(dns.browse(net))
            except (ValueError,OSError,TypeError,subprocess.SubprocessError):
                pass # Discovery failure must not tear down healthy sessions.
        worker=threading.Thread(target=browse,daemon=True)
        self.scan=(worker,server,now,result)
        try: worker.start()
        except RuntimeError:
            self.scan=None # Preserve existing sessions; retry after cooldown.
    def contact_candidate(self,server,address,candidates,now):
        context=getattr(server,"contact_scope",None)
        if server is not self.server or server.stop.is_set() or context is None or now<self.next_contact: return
        if self.contact_worker is not None:
            if self.contact_worker.is_alive(): return
            self.contact_worker.join(timeout=0);self.contact_worker=None
        endpoints=sorted({(r["address"],r["port"]) for r in candidates if (r["address"],r["port"])!=(address,server.port)})
        if not endpoints: return
        endpoint=endpoints[self.contact_cursor%len(endpoints)]
        self.contact_cursor+=1;self.next_contact=now+5
        def guard():
            return self.server is server and not server.stop.is_set() and server.policy_guard is not None and server.policy_guard()
        def work():
            from .shared_contact_link import exchange
            try: exchange(context,self.root,server.trust,server.network,*endpoint,guard)
            except (OSError,ValueError,EOFError,TypeError,KeyError,AttributeError,sqlite3.Error,RecursionError,subprocess.SubprocessError): pass
        self.contact_worker=threading.Thread(target=work,daemon=True)
        try: self.contact_worker.start()
        except RuntimeError: self.contact_worker=None

    def membership_candidate(self,server,address,candidates,now):
        # Independent of ecological descriptor and active mesh provisioning;
        # a policy change may temporarily leave observation as the only route.
        if server is not self.server or server.stop.is_set() or getattr(server,"membership_scope",None) is None or now<self.next_membership: return
        if self.membership_worker is not None:
            if self.membership_worker.is_alive(): return
            self.membership_worker.join(timeout=0);self.membership_worker=None
        endpoints=sorted({(r["address"],r["port"]) for r in candidates
                          if (r["address"],r["port"])!=(address,server.port)})
        if not endpoints: return
        endpoint=endpoints[self.membership_cursor%len(endpoints)]
        self.membership_cursor+=1;self.next_membership=now+10
        def guard():
            return (self.server is server and not server.stop.is_set()
                    and server.policy_guard is not None and server.policy_guard())
        def reconcile():
            from .shared_membership_exchange import exchange
            try: exchange(self.master,self.policy,self.root,server.trust,server.network,*endpoint,guard)
            except (OSError,ValueError,EOFError,TypeError,KeyError,AttributeError,RecursionError,subprocess.SubprocessError): pass
        self.membership_worker=threading.Thread(target=reconcile,daemon=True)
        try: self.membership_worker.start()
        except RuntimeError: self.membership_worker=None

    def recover_candidate(self,server,address,candidates,now):
        # No blocking network/SQLite work on the observation manager tick.
        # Keep at most one worker even across a world/policy change.
        if server is not self.server or server.stop.is_set() or getattr(server,"receipt_scope",None) is None or now<self.next_receipt:
            return
        if self.receipt_worker is not None:
            if self.receipt_worker.is_alive(): return
            self.receipt_worker.join(timeout=0);self.receipt_worker=None
        endpoints=sorted({(r["address"],r["port"]) for r in candidates
                          if (r["address"],r["port"])!=(address,server.port)})
        if not endpoints: return
        endpoint=endpoints[self.receipt_cursor%len(endpoints)]
        self.receipt_cursor+=1;self.next_receipt=now+30
        master,scope=server.receipt_scope
        cursors=self.receipt_cursors;resource_cursors=self.resource_receipt_cursors
        runtime=self.receipt_runtime
        frame_config=os.getenv("NEONOCEAN_SHARED_RECEIPT_FRAME_CONFIG")
        # Alternate kind per complete endpoint sweep, so each peer is
        # eligible for both classes even when the roster size is even.
        kind="resource" if frame_config and runtime is not None and self.receipt_turn%2 else "resident"
        if self.receipt_cursor%len(endpoints)==0: self.receipt_turn+=1
        def guard():
            return (self.server is server and not server.stop.is_set()
                    and server.policy_guard is not None and server.policy_guard())
        def recover():
            from .shared_escrow_recovery import recover_receipt
            try:
                recover_receipt(master,scope,self.root,server.trust,server.network,*endpoint,self.policy,guard,
                    cursors=resource_cursors if kind=="resource" else cursors,kind=kind,runtime=runtime,frame_config=frame_config)
            except (OSError,ValueError,EOFError,TypeError,KeyError,AttributeError,sqlite3.Error,RecursionError):
                pass
        self.receipt_worker=threading.Thread(target=recover,daemon=True)
        try: self.receipt_worker.start()
        except RuntimeError: self.receipt_worker=None

    def reap_outbound(self):
        # Retain cooldowns independently of the worker's lifetime. Finished
        # attempts must never occupy a discovery slot or prevent a later
        # retry, including when a scan completes between manager ticks.
        for endpoint,worker in list(self.outbound.items()):
            if not worker.is_alive():
                worker.join(timeout=0)
                self.outbound.pop(endpoint,None)

    def connect_candidate(self,server,address,candidates,now):
        if server is not self.server or server.stop.is_set(): return
        self.reap_outbound()
        self.cooldown={k:v for k,v in self.cooldown.items() if v>now}
        if len(self.cooldown)>=32 or not candidates: return
        start=self.cursor%len(candidates)
        # At most one outbound attempt per completed browse.
        for row in candidates[start:]+candidates[:start]:
            endpoint=(row["address"],row["port"])
            if endpoint==(address,server.port) or endpoint in self.cooldown or endpoint in self.outbound: continue
            self.cooldown[endpoint]=now+20;self.cursor+=1
            worker=threading.Thread(target=self.connect,args=(server,self.context,self.identity,*endpoint),daemon=True)
            self.outbound[endpoint]=worker
            try: worker.start()
            except RuntimeError: self.outbound.pop(endpoint,None)
            break
    def status(self):
        if self.server is None: return {"state":"independent","members":0,"ecologyWrites":False}
        with self.server.lock:
            # Round evaluation may expire sessions. Sample the published
            # session generation afterwards, not before it.
            local_round=self.server.activated_round() if getattr(self.server,"mesh_digest",None) is not None else None
            base=self.server.sessions.status()
            base["state"]="observation_only" if base["members"] else "independent"
            # Private IPC only: never published via discovery or phone summary.
            now=time.monotonic()
            endpoints={};rosters={};tiles={};views={};meshes={};rounds={}
            for identity,row in self.server.sessions.rows.items():
                address=row.get("authenticatedAddress")
                remaining=min(5000,int((row["deadline"]-now)*1000))
                if (address and remaining>0 and not row["compatibility"]["differences"]
                        and not row["compatibility"]["petProtection"]):
                    endpoints[identity]={"address":address,"remainingMs":remaining}
                    if w.hex64(row.get("topologyRoster")): rosters[identity]=row["topologyRoster"]
                    if w.hex64(row.get("tileRevision")): tiles[identity]=row["tileRevision"]
                    if w.hex64(row.get("meshGeneration")): meshes[identity]=row["meshGeneration"]
                    view_ms=min(remaining,int((row.get("topologyViewDeadline",0)-now)*1000))
                    if view_ms>0: views[identity]={"members":row["topologyView"],"remainingMs":view_ms}
                    round_ms=min(remaining,int((row.get("topologyRoundDeadline",0)-now)*1000))
                    if round_ms>0 and "topologyRound" in row:
                        if w.ACTIVATION_CAP in row["agreed"]["capabilities"]:
                            rounds[identity]={**row["topologyRound"],"remainingMs":round_ms}
            if endpoints: base["authenticatedEndpoints"]=endpoints
            if rosters: base["authenticatedRosters"]=rosters
            if tiles: base["authenticatedTileRevisions"]=tiles
            if views: base["authenticatedTopologyViews"]=views
            if meshes: base["authenticatedMeshGenerations"]=meshes
            if rounds: base["authenticatedTopologyRounds"]=rounds
            if getattr(self.server,"mesh_digest",None) is not None:
                base["localMeshGeneration"]=self.server.mesh_digest
                if local_round is not None and local_round["epoch"]==base["epoch"] and local_round["revision"]==base["revision"]:
                    base["localDurableRound"]=local_round
            if self.server.roster is not None:
                base["localRoster"]={"digest":self.server.roster,"approved":len(self.server.trust.pins)}
            context=getattr(self.server,"contact_scope",None)
            if context is not None:
                # A retained signature is not a live connection. Require
                # matching fresh term echoes before publishing motion hints.
                active=base.get("localDurableRound")
                ready={}
                if active is not None:
                    for peer,report in rounds.items():
                        if peer in views and all(report.get(k)==active[k] for k in ("digest","term","membershipEpoch")):
                            ready[peer]=min(report["remainingMs"],views[peer]["remainingMs"],endpoints[peer]["remainingMs"])
                view=context.group_views.summary(active,{self.server.identity[1],*ready},
                    owner=self.server.identity[1],remaining=ready)
                if view is not None: base["ecologyGroupView"]=view
            if self.server.local_frame is not None and time.monotonic()<self.server.local_deadline:
                base.update(projection.export(self.server.sessions,self.server.local_frame,self.server.descriptor,time.monotonic()))
                # Closure 4 status is derived from the exact authenticated
                # projection set.  It is intentionally observation-only: an
                # approved region owner is not a remote write authority.
                try:
                    topology=base["topology"]
                    approved=[row["peer"] for row in topology["regions"]]
                    live=list(base.get("authenticatedEndpoints",{}))
                    round_value=base.get("localDurableRound") or {}
                    closure=shared_closure46.mesh_view(
                        topology,approved,live,
                        membership_epoch=round_value.get("membershipEpoch"),
                    )
                    if self.fence is not None:
                        closure["phone"]=shared_closure46.phone_capability(
                            self.fence[1],self.opening_control["revision"])
                    base["closure46"]=closure
                except (ValueError,TypeError,KeyError,AttributeError):
                    # A missing/stale topology is a normal independent state;
                    # never publish a guessed group or ownership result.
                    base.pop("closure46",None)
            return base

class CycleMetrics:
    """Bounded local diagnostics, not renderer FPS or hardware temperature."""
    def __init__(self,clock=time.monotonic,cpu=time.process_time):
        from collections import deque
        self.clock=clock;self.cpu=cpu;self.samples=deque(maxlen=120)
        self.overruns=0
    def begin(self): return self.clock(),self.cpu()
    def finish(self,start):
        wall=max(0,int((self.clock()-start[0])*1000))
        cpu=max(0,int((self.cpu()-start[1])*1000))
        self.samples.append((wall,cpu))
        if wall>2000: self.overruns+=1
        walls=sorted(x[0] for x in self.samples)
        index=(95*len(walls)+99)//100-1
        return {"version":1,"samples":len(walls),"cycleMs":wall,"cpuMs":cpu,
                "p95CycleMs":walls[index],"maxCycleMs":walls[-1],"overruns":self.overruns,
                "cadenceDegraded":wall>2000}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("root","policy","master","repo"): p.add_argument("--"+arg,type=Path,required=True)
    p.add_argument("--runtime",type=Path,help="explicit active private renderer runtime for local observation IPC")
    p.add_argument("--layout",type=Path,help="optional owner-only physical display calibration JSON")
    args=p.parse_args();owner=Auto(args.root,args.policy,args.master,args.repo)
    if args.runtime is not None:
        status_ipc.private_root(args.runtime)
        owner.receipt_runtime=args.runtime
    events=shared_events.Events()
    from .shared_event_replay import Replay
    replay=Replay(args.master)
    metrics=CycleMetrics()
    owner.opening_control=shared_control.read(args.master)
    try:
        while shared_control.managed_runtime_allowed(os.environ) and shared_control.revision_allowed(args.master,owner.opening_control):
            cycle_started=time.monotonic()
            measured=metrics.begin()
            config=None;revision=None
            if args.layout is not None:
                from . import shared_display
                try:
                    config=shared_display.read_config(args.layout)
                    revision=shared_display.layout(config)["revision"]
                except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError):
                    config=None;revision=None
            if owner.tile_revision!=revision:
                owner.close();owner.tile_revision=revision
            owner.tick()
            if not shared_control.managed_runtime_allowed(os.environ) or not shared_control.revision_allowed(args.master,owner.opening_control): break
            sampled_monotonic=time.monotonic()
            current=owner.status()
            if config is not None and owner.server is not None and "topology" in current:
                from . import shared_display
                try:
                    calibrated=shared_display.preview(config,current["topology"],owner.server.identity[1])
                    if calibrated is not None:
                        current["displayLayout"]=calibrated
                        current["displaySeams"]=shared_display.seams(config,calibrated)
                        if shared_display.tile_agreement(calibrated,current,owner.server.roster,owner.server.tile_revision):
                            current["displayTile"]={"version":1,"revision":calibrated["revision"],"ecologyWrites":False,
                                "remainingMs":min(e["remainingMs"] for e in current["authenticatedEndpoints"].values())}
                        if "closure46" in current:
                            stitched=shared_closure46.display_gate(
                                config,current["topology"] | {"closure46":current["closure46"]},current,
                                local_peer=owner.server.identity[1],
                                local_roster=owner.server.roster,
                                local_revision=owner.server.tile_revision,
                                presented=False,
                            )
                            current["closure46"]={**current["closure46"],"display":stitched}
                except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError):
                    pass # Fall back to normal observation; do not alter ecology.
            summary=status_ipc.summary(current)
            scope=owner.fence[1] if owner.fence is not None else None
            feed=events.sample(scope,summary)
            if feed is not None: current["eventFeed"]=feed
            # Durable history is independent of the existing 8-event status
            # ring. A history failure must not stop the aquarium or leases.
            try:
                if owner.fence is None:
                    replay.suspend()
                elif owner.policy_matches(owner.fence[0]):
                    replay.sample(scope,owner.opening_control["revision"],owner.fence[0],summary)
                else: replay.suspend()
            except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError):
                replay.suspend()
            # Private runtime only; status summary intentionally omits metrics.
            current["localPerformance"]=metrics.finish(measured)
            current["controlRevision"]=owner.opening_control["revision"]
            if not shared_control.managed_runtime_allowed(os.environ) or not shared_control.revision_allowed(args.master,owner.opening_control): break
            if args.runtime is not None:
                if owner.fence is None: status_ipc.remove(args.runtime)
                else: status_ipc.publish(args.runtime,owner.fence[1],current,sampled_monotonic=sampled_monotonic)
            print(json.dumps(status_ipc.summary(current),separators=(",",":")),flush=True)
            # Local cadence only: never wait for another renderer or catch up
            # with a burst after a slow cycle.
            time.sleep(max(0.1,2-(time.monotonic()-cycle_started)))
    except KeyboardInterrupt: pass
    finally:
        owner.close()
        if args.runtime is not None: status_ipc.remove(args.runtime)

if __name__=="__main__": main()
