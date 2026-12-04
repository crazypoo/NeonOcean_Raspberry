"""Owner-local orchestration from an already independently staged birth.

Read-only pinned TLS publishes exact fence/readiness evidence. Only local
ticks acknowledge or advance. This does not stage or resume a live world.
"""
import secrets
import socket
from pathlib import Path
from . import shared_birth_fence as birth_fence, shared_birth_identity as identity
from . import shared_birth_release as birth, shared_independent_release as release
from . import shared_gestation_commit as gestation, shared_offline_apply as offline
from . import shared_settlement as settlement, shared_v2_capsule as cap
from . import shared_tls as tls, shared_peer as peer, shared_contract as wire
from .shared_birth_terminal_link import Endpoint, ALPN, LIMIT
from .worlds import Worlds
from .world_store import WorldStore
from deployment.software_release import shared_external_fence

DOMAIN="birth-terminal-bootstrap-v1"

class BootstrapEndpoint:
    def __init__(self,master,identity_root,trust,network,request,*,confirm,policy_guard=lambda:True):
        offline.require_confirmation(confirm)
        if not wire.hex64(request): raise ValueError("birth bootstrap request")
        self.master=Path(master);self.identity_root=identity_root;self.trust=trust
        self.network=network;self.request=request;self.confirm=confirm;self.policy_guard=policy_guard
        self.server_ctx,local=tls.context(identity_root,trust,True)
        self.client_ctx,other=tls.context(identity_root,trust,False)
        if local!=other or len(trust.pins)!=1: raise ValueError("birth bootstrap exact peer")
        self.key,self.owner,pub=local
        self.remote=next(iter(trust.pins))
        if self.owner==self.remote: raise ValueError("birth bootstrap self peer")
        self.pins={self.owner:pub,self.remote:bytes.fromhex(trust.pins[self.remote])}
        self.scope=Worlds(self.master).context()
        for ctx in (self.server_ctx,self.client_ctx): ctx.set_alpn_protocols([ALPN])
        self.terminal=None
        self.proposal,self.role,_=self.read_bootstrap()
        self.attach_terminal()

    def require_policy(self):
        Endpoint.require_policy(self)

    def authenticate(self,sock):
        Endpoint.authenticate(self,sock)

    def read_bootstrap(self):
        self.require_policy()
        root=Worlds(self.master).world_root(self.scope["worldId"])
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            released=release.present(root)
            pending=None if released else release.unpublished_terminal(root,store.db)
            if released or pending is not None:
                value=release.guard(root,store.db) if released else pending["body"]
                if value.get("kind")!=birth.KIND or value["localPublic"]!=self.pins[self.owner].hex() or value["peerPublic"]!=self.pins[self.remote].hex():
                    raise ValueError("birth bootstrap release identity")
                plan=value["plan"];role=value["role"]
                proposal=identity.proposal(plan["request"],plan["mother"],plan["father"])
                state={"fence":None,"peerFence":None,"ready":None,"paired":True}
            else:
                proposal,owner,remote,local,peer_proof=birth_fence._evidence(store,self.scope,self.request,self.key,self.pins)
                if (owner,remote)!=(self.owner,self.remote) or offline.seal_read(root).get("externalQuarantine") is not True:
                    raise ValueError("birth bootstrap fenced owner")
                role="mother" if proposal["body"]["mother"]["owner"]==owner else "father"
                path=shared_external_fence(root).parent
                ready_path=path/"birth-engine-ready.json"
                ready=settlement.private_read(ready_path) if ready_path.exists() or ready_path.is_symlink() else None
                if ready is not None:
                    if peer_proof is None: raise ValueError("birth bootstrap readiness without dual fence")
                    birth_fence.verify_engine_ready(proposal,role,ready,self.pins)
                pair_path=path/"birth-engine-pair.json"
                paired=pair_path.exists() or pair_path.is_symlink()
                if paired:
                    plan,actual,_=gestation.context(store,self.scope,self.request,self.key,self.pins)
                    if actual!=role or plan["proposalDigest"]!=proposal["digest"]: raise ValueError("birth bootstrap pair binding")
                state={"fence":local,"peerFence":peer_proof,"ready":ready,"paired":paired}
            other="father" if role=="mother" else "mother"
            if proposal["body"]["requestId"]!=self.request or proposal["body"][role]["owner"]!=self.owner or proposal["body"][other]["owner"]!=self.remote:
                raise ValueError("birth bootstrap proposal binding")
        finally: store.close()
        self.require_policy()
        if hasattr(self,"proposal") and (proposal!=self.proposal or role!=self.role):
            raise ValueError("birth bootstrap proposal changed")
        return proposal,role,state

    def attach_terminal(self):
        if self.terminal is not None: return True
        if not self.read_bootstrap()[2]["paired"]: return False
        endpoint=Endpoint(self.master,self.identity_root,self.trust,self.network,self.request,
                          confirm=self.confirm,policy_guard=self.policy_guard,auto_prepare=True,auto_commit=True)
        if endpoint.plan["proposalDigest"]!=self.proposal["digest"] or endpoint.role!=self.role:
            raise ValueError("birth bootstrap terminal binding")
        self.terminal=endpoint
        return True

    def query(self,nonce):
        return {"kind":"birth_bootstrap_query_v1","request":self.request,"proposalDigest":self.proposal["digest"],"nonce":nonce}

    def handle(self,sock):
        self.require_policy();self.authenticate(sock)
        req=tls.receive(sock,2048)
        nonce=req.get("nonce") if isinstance(req,dict) else None
        if not wire.hex64(nonce): raise ValueError("birth bootstrap nonce")
        if req==self.query(nonce):
            state=self.read_bootstrap()[2]
            proof=cap.signed(DOMAIN,{"version":1,"request":self.request,"proposalDigest":self.proposal["digest"],
                "nonce":nonce,"role":self.role,**state},self.key)
            self.require_policy()
            return tls.send(sock,proof,LIMIT)
        if not self.attach_terminal(): raise ValueError("birth bootstrap plan not ready")
        return self.terminal.dispatch(sock,req)

    def pull(self,address,port):
        self.require_policy();nonce=secrets.token_hex(32)
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("birth bootstrap port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                tls.send(sock,self.query(nonce),2048)
                envelope=tls.receive(sock,LIMIT)
        value=cap.verify(DOMAIN,envelope,self.remote,self.pins)
        other="father" if self.role=="mother" else "mother"
        if (set(value)!={"version","request","proposalDigest","nonce","role","fence","peerFence","ready","paired"}
                or value["version"]!=1 or value["request"]!=self.request or value["proposalDigest"]!=self.proposal["digest"]
                or value["nonce"]!=nonce or value["role"]!=other or type(value["paired"]) is not bool):
            raise ValueError("birth bootstrap response binding")
        if value["fence"] is not None:
            birth_fence.verify(self.proposal,self.remote,value["fence"],self.pins)
        if value["peerFence"] is not None:
            if value["fence"] is None: raise ValueError("birth bootstrap peer fence without local")
            birth_fence.verify(self.proposal,self.owner,value["peerFence"],self.pins)
        if value["ready"] is not None:
            if value["peerFence"] is None: raise ValueError("birth bootstrap readiness without dual fence")
            birth_fence.verify_engine_ready(self.proposal,other,value["ready"],self.pins)
        self.require_policy()
        return value

    def tick(self,address,port,repo,godot_bin,*,ticks=300,max_steps=1):
        if type(ticks) is not int or not 30<=ticks<=300 or type(max_steps) is not int or not 1<=max_steps<=32:
            raise ValueError("birth bootstrap tick budget")
        self.require_policy()
        waiting={"released":False,"outcome":None,"ack":None}
        if self.attach_terminal():
            # Both sides must retain the pair before commitment queries. A
            # temporary absent peer is not a failed pregnancy.
            state=self.terminal.state()
            if state["released"] or state["outcome"] is not None or self.terminal.can_continue_locally():
                # Durable dual commitment and retained maternal candidate
                # already carry the paternal authority. A network partition
                # cannot freeze the detached native maternal countdown.
                return self.terminal.tick(address,port,repo,godot_bin,ticks=ticks,max_steps=max_steps)
            try: remote=self.pull(address,port)
            except (OSError,EOFError): return waiting
            if not remote["paired"]: return waiting
            return self.terminal.tick(address,port,repo,godot_bin,ticks=ticks,max_steps=max_steps)
        state=self.read_bootstrap()[2]
        try: remote=self.pull(address,port)
        except (OSError,EOFError): return waiting
        self.require_policy()
        if state["peerFence"] is None and remote["fence"] is not None:
            birth_fence.acknowledge(self.master,self.request,self.key,self.pins,remote["fence"],confirm=self.confirm)
            state=self.read_bootstrap()[2]
        if state["peerFence"] is not None and state["ready"] is None:
            self.require_policy()
            birth_fence.engine_prepare(self.master,self.request,self.key,self.pins,repo,godot_bin,confirm=self.confirm)
            state=self.read_bootstrap()[2]
        if state["ready"] is not None and remote["ready"] is not None:
            self.require_policy()
            birth_fence.pair_engine_ready(self.master,self.request,self.key,self.pins,remote["ready"],confirm=self.confirm)
            self.attach_terminal()
        return waiting
