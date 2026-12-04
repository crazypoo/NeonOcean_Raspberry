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
from . import shared_settlement as settlement
from .shared_transaction import canonical
from .worlds import Worlds
from .world_store import WorldStore
from .shared_terminal_link import Listener

ALPN="neonocean-birth-terminal-v1"
LIMIT=32768
DOMAIN="birth-terminal-state-v1"


class Endpoint:
    def __init__(self,master,identity_root,trust,network,request,*,confirm,policy_guard=lambda:True):
        offline.require_confirmation(confirm)
        if not wire.hex64(request): raise ValueError("birth terminal request")
        self.master=Path(master);self.network=network;self.request=request
        self.confirm=confirm;self.trust=trust;self.policy_guard=policy_guard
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
                plan,role,path,_=parent.committed(store,self.scope,self.request,self.key,self.pins)
                terminal=ack=None
                if store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(outcome.TABLE,)).fetchone():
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

    def handle(self,sock):
        self.require_policy();self.authenticate(sock)
        req=tls.receive(sock,2048)
        nonce=req.get("nonce") if isinstance(req,dict) else None
        if not wire.hex64(nonce) or req!=self.query(nonce): raise ValueError("birth terminal query binding")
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
        if self.role=="mother" and state["outcome"] is None:
            self.require_policy()
            outcome.advance_and_export(self.master,self.request,self.key,self.pins,repo,godot_bin,
                                       max_steps=max_steps,ticks=ticks,confirm=self.confirm)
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
    a=p.parse_args()
    if not 1<=a.rounds<=32 or not 30<=a.ticks<=300 or not 1<=a.port<=65535 or not 1<=a.peer_port<=65535:
        p.error("birth terminal bounds")
    if a.peer_cert.stat().st_size>8192: p.error("birth terminal certificate budget")
    e=Endpoint(a.master,a.identity_root,tls.Trust([a.peer_cert.read_text()]),
               ipaddress.IPv4Network(a.network,strict=True),a.request,confirm=a.confirm)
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
                        if e.pull(a.peer_address,a.peer_port)["released"]: break
                    except (OSError,EOFError): pass
            except (OSError,sqlite3.Error): pass
            time.sleep(1)
    finally: listener.close();worker.join(7)


if __name__=="__main__": main()
