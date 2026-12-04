"""Explicit stopped-world birth continuation and terminal exchange.

Each process owns ONLY its local sealed world. Mutual TLS serves read-only
committed evidence. Local ticks use the existing native progress and release
APIs; no remote engine start, reservation, mutation or synthetic birth.
"""
import argparse
import ipaddress
import json
import socket
import sqlite3
import threading
import time
from pathlib import Path
from . import shared_tls as tls, shared_peer as peer, shared_contract as wire
from . import shared_v2_capsule as cap, shared_offline_apply as offline
from . import shared_parent_reference as parent, shared_birth_outcome as outcome
from . import shared_birth_release as birth, shared_independent_release as release
from . import shared_settlement as settlement, shared_gestation_commit as gestation
from .shared_transaction import canonical
from .worlds import Worlds
from .world_store import WorldStore
from .shared_terminal_link import Listener

ALPN="neonocean-birth-terminal-v1"
LIMIT=32768
DOMAIN="birth-terminal-state-v1"
PARENT_DOMAIN="birth-terminal-parent-v1"
COMMIT_DOMAIN="birth-terminal-commit-v1"


class Endpoint:
    def __init__(self,master,identity_root,trust,network,request,*,confirm,policy_guard=lambda:True,auto_prepare=False,auto_commit=False):
        offline.require_confirmation(confirm)
        if not wire.hex64(request): raise ValueError("birth terminal request")
        self.master=Path(master);self.network=network;self.request=request
        if type(auto_prepare) is not bool or type(auto_commit) is not bool or (auto_commit and not auto_prepare):
            raise ValueError("birth terminal preparation flag")
        self.auto_commit=auto_commit
        self.confirm=confirm;self.trust=trust;self.policy_guard=policy_guard
        self.auto_prepare=auto_prepare
        self.server_ctx,local=tls.context(identity_root,trust,True)
        self.client_ctx,other=tls.context(identity_root,trust,False)
        if local!=other or len(trust.pins)!=1: raise ValueError("birth terminal exact peer")
        self.key,self.owner,pub=local
        self.remote=next(iter(trust.pins))
        if self.owner==self.remote: raise ValueError("birth terminal self peer")
        self.pins={self.owner:pub,self.remote:bytes.fromhex(trust.pins[self.remote])}
        self.scope=Worlds(self.master).context()
        for ctx in (self.server_ctx,self.client_ctx): ctx.set_alpn_protocols([ALPN])
        self.plan,self.role,_=self.read_local()

    def require_policy(self):
        if not self.policy_guard(): raise ValueError("birth terminal policy denied")
        worlds=Worlds(self.master)
        if worlds.transitioning() or worlds.context()!=self.scope:
            raise ValueError("birth terminal activation changed")

    def read_local(self):
        self.require_policy()
        root=Worlds(self.master).world_root(self.scope["worldId"])
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            released=release.present(root)
            pending=None if released else release.unpublished_terminal(root,store.db)
            if released or pending is not None:
                value=release.guard(root,store.db) if released else pending["body"]
                if value.get("kind")!=birth.KIND: raise ValueError("birth terminal release kind")
                plan,role=value["plan"],value["role"]
                terminal,ack=value["outcome"],value["ack"]
                if value["localPublic"]!=self.pins[self.owner].hex() or value["peerPublic"]!=self.pins[self.remote].hex():
                    raise ValueError("birth terminal release peer binding")
            else:
                if self.auto_commit:
                    plan,role,path=gestation.context(store,self.scope,self.request,self.key,self.pins)
                    record=gestation.read_record(store,plan,role,path,self.pins)
                    dual=record is not None and record[1] is not None
                else:
                    plan,role,path,_=parent.committed(store,self.scope,self.request,self.key,self.pins)
                    dual=True
                terminal=ack=None
                if store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(outcome.TABLE,)).fetchone():
                    if not dual: raise ValueError("birth terminal outcome without dual commitment")
                    rows=store.db.execute("SELECT request,role,outcome,ack FROM "+outcome.TABLE+" LIMIT 2").fetchall()
                    if len(rows)!=1 or rows[0][:2]!=(self.request,role): raise ValueError("birth terminal local record")
                    raw=rows[0][2];terminal=json.loads(raw)
                    if canonical(terminal)!=raw or settlement.private_read(path/"birth-terminal-outcome.json")!=terminal:
                        raise ValueError("birth terminal local outcome anchor")
                    if role=="mother" and terminal["body"]!=outcome.local_terminal(store,plan,path,self.pins):
                        raise ValueError("birth terminal native checkpoint changed")
                    if rows[0][3] is not None:
                        ack=json.loads(rows[0][3])
                        if canonical(ack)!=rows[0][3] or settlement.private_read(path/"birth-terminal-ack.json")!=ack:
                            raise ValueError("birth terminal local ack anchor")
            other="father" if role=="mother" else "mother"
            if (plan["request"]!=self.request or plan[role]["owner"]!=self.owner
                    or plan[other]["owner"]!=self.remote):
                raise ValueError("birth terminal plan owner")
            if terminal is not None: outcome.verify(plan,terminal,self.pins)
            if ack is not None: outcome.verify_ack(plan,terminal,ack,self.pins)
            if released and (terminal is None or ack is None): raise ValueError("birth terminal incomplete release")
            state={"outcome":terminal,"ack":ack,"released":released}
        finally: store.close()
        self.require_policy()
        if hasattr(self,"plan") and (self.plan!=plan or self.role!=role):
            raise ValueError("birth terminal local plan changed")
        return plan,role,state

    def state(self):
        return self.read_local()[2]

    def authenticate(self,sock):
        owner,pub=self.trust.identify(sock.getpeercert(binary_form=True))
        if owner!=self.remote or pub!=self.pins[self.remote] or sock.selected_alpn_protocol()!=ALPN:
            raise ValueError("birth terminal TLS binding")

    def query(self,nonce):
        return {"kind":"birth_terminal_query_v1","request":self.request,"planDigest":cap.hash_value(self.plan),"nonce":nonce}

    def parent_query(self,nonce):
        return {**self.query(nonce),"kind":"birth_terminal_parent_v1"}

    def commit_query(self,nonce):
        return {**self.query(nonce),"kind":"birth_terminal_commit_v1"}

    def commitment(self):
        """Serve only locally committed SQLite evidence. An external decision
        ahead of SQLite must be replayed by the owner, never advertised."""
        self.require_policy()
        root=Worlds(self.master).world_root(self.scope["worldId"])
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            plan,role,path=gestation.context(store,self.scope,self.request,self.key,self.pins)
            if plan!=self.plan or role!=self.role: raise ValueError("birth commitment binding")
            row=gestation.read_record(store,plan,role,path,self.pins)
            proof,remote=row if row is not None else (None,None)
        finally: store.close()
        self.require_policy()
        return proof,remote

    def pull_commitment(self,address,port):
        import secrets
        self.require_policy()
        nonce=secrets.token_hex(32)
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("birth commitment port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                tls.send(sock,self.commit_query(nonce),2048)
                envelope=tls.receive(sock,LIMIT)
        value=cap.verify(COMMIT_DOMAIN,envelope,self.remote,self.pins)
        other="father" if self.role=="mother" else "mother"
        expected={"version":1,"request":self.request,"planDigest":cap.hash_value(self.plan),
                  "nonce":nonce,"role":other}
        if not isinstance(value,dict) or set(value)!=set(expected)|{"localProof","peerProof"} or any(value[k]!=v for k,v in expected.items()):
            raise ValueError("birth commitment response binding")
        local,remote=value["localProof"],value["peerProof"]
        if local is None:
            if remote is not None: raise ValueError("birth commitment missing local proof")
        elif other=="father":
            gestation.verify_father(self.plan,local,self.pins)
            if remote is not None: gestation.verify_mother(self.plan,remote,local,self.pins)
        else:
            gestation.verify_mother(self.plan,local,remote,self.pins)
        self.require_policy()
        return local,remote

    def commit_pair(self,address,port):
        """Father commits first; mother reserves second; father acknowledges.
        Only this local scheduler writes, and every step is idempotent."""
        local,remote=self.commitment()
        if local is not None and remote is not None: return True
        if self.role=="father" and local is None:
            self.require_policy()
            result=gestation.commit(self.master,self.request,self.key,self.pins,confirm=self.confirm)
            local=result["localProof"]
        try: incoming,echo=self.pull_commitment(address,port)
        except (OSError,EOFError): return False
        if incoming is None: return False
        self.require_policy()
        if self.role=="mother":
            gestation.commit(self.master,self.request,self.key,self.pins,incoming,confirm=self.confirm)
        else:
            if echo!=local: raise ValueError("birth commitment father proof conflict")
            gestation.acknowledge(self.master,self.request,self.key,self.pins,incoming,confirm=self.confirm)
        self.require_policy()
        local,remote=self.commitment()
        return local is not None and remote is not None

    def preparation(self):
        """Read retained evidence only; a TLS handler never creates a parent
        reference, reserves a parent, or invokes the native engine."""
        self.require_policy()
        root=Worlds(self.master).world_root(self.scope["worldId"])
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            if release.present(root) or release.unpublished_terminal(root,store.db) is not None:
                return None,False,False
            plan,role,path,_=parent.committed(store,self.scope,self.request,self.key,self.pins)
            if plan!=self.plan or role!=self.role: raise ValueError("birth parent preparation binding")
            try: reference=settlement.private_read(path/"birth-parent-reference.json")
            except FileNotFoundError: reference=None
            if reference is not None and parent.verify(plan,role,reference,self.pins)!=parent.projection(store.load()["data"],plan,role):
                raise ValueError("birth parent preparation stale reference")
            candidate=path/"birth-maternal-candidate.json"
            prepared=candidate.exists() or candidate.is_symlink()
            native=store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(parent.fence.NATIVE_GESTATION_TABLE,)).fetchone() is not None
            if native and (not prepared or reference is None or role!="mother"):
                raise ValueError("birth parent preparation incomplete native record")
        finally: store.close()
        self.require_policy()
        return reference,prepared,native

    def pull_parent(self,address,port):
        import secrets
        self.require_policy()
        nonce=secrets.token_hex(32)
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("birth parent port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                tls.send(sock,self.parent_query(nonce),2048)
                proof=tls.receive(sock,LIMIT)
        value=cap.verify(PARENT_DOMAIN,proof,self.remote,self.pins)
        other="father" if self.role=="mother" else "mother"
        expected={"version":1,"request":self.request,"planDigest":cap.hash_value(self.plan),
                  "nonce":nonce,"role":other}
        if not isinstance(value,dict) or set(value)!=set(expected)|{"reference"} or any(value[k]!=v for k,v in expected.items()):
            raise ValueError("birth parent response binding")
        ref=value["reference"]
        if ref is not None: parent.verify(self.plan,other,ref,self.pins)
        self.require_policy()
        return ref

    def can_continue_locally(self):
        """No new remote commitment is needed after a signed paternal
        reference has been retained. Preparation still validates the exact
        candidate and the native progress path verifies every checkpoint.
        A file-presence signal alone never authorizes a native tick.
        """
        self.require_policy()
        if self.role!="mother" or not self.auto_prepare:
            return False
        local,remote=self.commitment()
        if local is None or remote is None: return False
        reference,prepared,native=self.preparation()
        return reference is not None and (prepared or native)

    def prepare_native(self,address,port,repo,godot_bin):
        """Advance only a locally opted-in, already dual-committed world.
        Recover the retained maternal candidate without requesting the peer
        again. The actual native materialization remains owner-local."""
        local,prepared,native=self.preparation()
        if native:
            # Validate the committed initial checkpoint before accepting it
            # as the recovery opening. This is idempotent; no engine rerun.
            self.require_policy()
            parent.materialize_native(self.master,self.request,self.key,self.pins,repo,godot_bin,confirm=self.confirm)
            self.require_policy()
            return True
        if local is None:
            self.require_policy()
            parent.export_parent(self.master,self.request,self.key,self.pins,confirm=self.confirm)
        if self.role!="mother": return True
        incoming=None
        if not prepared:
            try: incoming=self.pull_parent(address,port)
            except (OSError,EOFError): return False
            if incoming is None: return False
        self.require_policy()
        parent.prepare_maternal(self.master,self.request,self.key,self.pins,incoming,confirm=self.confirm)
        self.require_policy()
        parent.materialize_native(self.master,self.request,self.key,self.pins,repo,godot_bin,confirm=self.confirm)
        self.require_policy()
        return True

    def handle(self,sock):
        self.require_policy();self.authenticate(sock)
        return self.dispatch(sock,tls.receive(sock,2048))

    def dispatch(self,sock,req):
        self.require_policy();self.authenticate(sock)
        nonce=req.get("nonce") if isinstance(req,dict) else None
        if not wire.hex64(nonce): raise ValueError("birth terminal query binding")
        if req==self.commit_query(nonce):
            if not self.auto_commit: raise ValueError("birth commitment exchange disabled")
            local,remote=self.commitment()
            proof=cap.signed(COMMIT_DOMAIN,{"version":1,"request":self.request,"planDigest":cap.hash_value(self.plan),
                "nonce":nonce,"role":self.role,"localProof":local,"peerProof":remote},self.key)
            self.require_policy()
            return tls.send(sock,proof,LIMIT)
        if req==self.parent_query(nonce):
            if not self.auto_prepare: raise ValueError("birth parent exchange disabled")
            if self.auto_commit:
                local,remote=self.commitment()
                ref=None if local is None or remote is None else self.preparation()[0]
            else:
                ref,_,_=self.preparation()
            proof=cap.signed(PARENT_DOMAIN,{"version":1,"request":self.request,"planDigest":cap.hash_value(self.plan),
                "nonce":nonce,"role":self.role,"reference":ref},self.key)
            self.require_policy()
            return tls.send(sock,proof,LIMIT)
        if req!=self.query(nonce): raise ValueError("birth terminal query binding")
        state=self.state()
        proof=cap.signed(DOMAIN,{"version":1,"request":self.request,"planDigest":cap.hash_value(self.plan),
            "nonce":nonce,"role":self.role,**state},self.key)
        self.require_policy()
        tls.send(sock,proof,LIMIT)

    def pull(self,address,port):
        import secrets
        self.require_policy();nonce=secrets.token_hex(32)
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("birth terminal port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                tls.send(sock,self.query(nonce),2048)
                proof=tls.receive(sock,LIMIT)
        value=cap.verify(DOMAIN,proof,self.remote,self.pins)
        other="father" if self.role=="mother" else "mother"
        if (set(value)!={"version","request","planDigest","nonce","role","outcome","ack","released"}
                or value["version"]!=1 or value["request"]!=self.request or value["planDigest"]!=cap.hash_value(self.plan)
                or value["nonce"]!=nonce or value["role"]!=other or type(value["released"]) is not bool):
            raise ValueError("birth terminal response binding")
        terminal,ack=value["outcome"],value["ack"]
        if terminal is not None: outcome.verify(self.plan,terminal,self.pins)
        if ack is not None:
            if terminal is None: raise ValueError("birth terminal ack without outcome")
            outcome.verify_ack(self.plan,terminal,ack,self.pins)
        if value["released"] and (terminal is None or ack is None): raise ValueError("birth terminal incomplete remote release")
        self.require_policy()
        return value

    def tick(self,address,port,repo,godot_bin,*,ticks=300,max_steps=1):
        """Only local invocation may advance or release. Repeated ticks recover
        the same terminal proof after a disconnect or interrupted publication."""
        if type(ticks) is not int or not 30<=ticks<=300 or type(max_steps) is not int or not 1<=max_steps<=32:
            raise ValueError("birth terminal native tick budget")
        self.require_policy()
        state=self.state()
        if state["released"]: return state
        if state["outcome"] is not None and state["ack"] is not None:
            # Already committed terminal evidence suffices for publication,
            # without waiting for a peer that may already be running again.
            kwargs={"ack":state["ack"]} if self.role=="mother" else {}
            birth.settle_and_release(self.master,self.request,self.key,self.pins,state["outcome"],
                                     role=self.role,confirm=self.confirm,**kwargs)
            return self.state()
        if self.auto_commit and state["outcome"] is None:
            if not self.commit_pair(address,port): return state
        if self.auto_prepare and state["outcome"] is None:
            if not self.prepare_native(address,port,repo,godot_bin): return state
        if self.role=="mother" and state["outcome"] is None:
            self.require_policy()
            outcome.advance_and_export(self.master,self.request,self.key,self.pins,repo,godot_bin,
                                       max_steps=max_steps,ticks=ticks,confirm=self.confirm,require_policy=self.require_policy)
            self.require_policy()
            state=self.state()
            if state["outcome"] is None: return state
        try: remote=self.pull(address,port)
        except (OSError,EOFError): return state
        self.require_policy()
        if self.role=="father" and remote["outcome"] is not None:
            birth.settle_and_release(self.master,self.request,self.key,self.pins,remote["outcome"],
                                     role="father",confirm=self.confirm)
        elif self.role=="mother" and remote["ack"] is not None:
            if remote["outcome"]!=state["outcome"]: raise ValueError("birth terminal outcome conflict")
            birth.settle_and_release(self.master,self.request,self.key,self.pins,state["outcome"],
                                     role="mother",ack=remote["ack"],confirm=self.confirm)
        return self.state()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("master","identity-root","peer-cert","repo","godot"):
        p.add_argument("--"+name,type=Path,required=True)
    for name in ("request","network","address","peer-address","confirm"):
        p.add_argument("--"+name,required=True)
    for name in ("port","peer-port"):
        p.add_argument("--"+name,type=int,required=True)
    p.add_argument("--rounds",type=int,default=8)
    p.add_argument("--ticks",type=int,default=300)
    p.add_argument("--auto-prepare",action="store_true",help="exchange committed parent references and materialize the sealed native candidate locally")
    p.add_argument("--auto-commit",action="store_true",help="exchange and persist gestation commitments after paired engine readiness; implies --auto-prepare")
    p.add_argument("--auto-bootstrap",action="store_true",help="resume independently staged parents through readiness and terminal settlement")
    a=p.parse_args()
    if not 1<=a.rounds<=32 or not 30<=a.ticks<=300 or not 1<=a.port<=65535 or not 1<=a.peer_port<=65535:
        p.error("birth terminal bounds")
    if a.peer_cert.stat().st_size>8192: p.error("birth terminal certificate budget")
    if a.auto_bootstrap:
        from .shared_birth_bootstrap import BootstrapEndpoint
        endpoint=BootstrapEndpoint
        flags={}
    else:
        endpoint=Endpoint
        flags={"auto_prepare":a.auto_prepare or a.auto_commit,"auto_commit":a.auto_commit}
    e=endpoint(a.master,a.identity_root,tls.Trust([a.peer_cert.read_text()]),
               ipaddress.IPv4Network(a.network,strict=True),a.request,confirm=a.confirm,**flags)
    listener=Listener(e,a.address,a.port,peer_address=a.peer_address)
    worker=threading.Thread(target=listener.serve,daemon=True);worker.start()
    try:
        for _ in range(a.rounds):
            try:
                state=e.tick(a.peer_address,a.peer_port,a.repo,a.godot,ticks=a.ticks)
                print(json.dumps({"role":e.role,"released":state["released"],
                                  "terminal":state["outcome"] is not None,"acknowledged":state["ack"] is not None}),flush=True)
                if state["released"]:
                    try:
                        terminal=e.terminal if a.auto_bootstrap else e
                        if terminal.pull(a.peer_address,a.peer_port)["released"]: break
                    except (OSError,EOFError): pass
            except (OSError,sqlite3.Error): pass
            time.sleep(1)
    finally: listener.close();worker.join(7)


if __name__=="__main__": main()
