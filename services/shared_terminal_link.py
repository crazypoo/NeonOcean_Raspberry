"""Opt-in terminal receipt transport for ONE already staged disposable migration.

Separate mutual TLS ALPN, exact transaction/peer pins, read-only listener.
Only the explicitly invoked LOCAL owner tick can reconcile or release.
No remote stage, prepare, snapshot upload, export initiation or guest writes.
"""
import argparse
import json
import socket
import sqlite3
import threading
import time
from pathlib import Path
from . import shared_contract as wire, shared_tls as tls, shared_peer as peer
from . import shared_transaction as tx, shared_offline_apply as offline
from . import shared_independent_release as release, shared_world_fence as fence
from .worlds import Worlds
from .world_store import WorldStore

ALPN="neonocean-terminal-v1"
LIMIT=2048
PHASES={"source":("exported","aborted"),"target":("imported","abort_acknowledged")}

class Endpoint:
    def __init__(self,master,identity_root,trust,value,network,*,confirm):
        offline.require_confirmation(confirm)
        self.master=Path(master);self.value=tx.intent(value);self.id=self.value["id"]
        self.confirm=confirm;self.network=network;self.trust=trust
        self.server_ctx,local=tls.context(identity_root,trust,True)
        self.client_ctx,other=tls.context(identity_root,trust,False)
        if local!=other: raise ValueError("terminal local identity changed")
        self.key,self.owner,pub=local
        self.role=next((r for r in PHASES if self.value[r]==self.owner),None)
        if self.role is None: raise ValueError("terminal owner")
        self.remote_role="target" if self.role=="source" else "source"
        self.remote=self.value[self.remote_role]
        if set(trust.pins)!={self.remote}: raise ValueError("terminal exact peer pin required")
        self.pins={self.owner:pub,self.remote:bytes.fromhex(trust.pins[self.remote])}
        for ctx in (self.server_ctx,self.client_ctx): ctx.set_alpn_protocols([ALPN])
        # Bind to actual local record, not arbitrary caller data.
        self.state()

    def state(self):
        worlds=Worlds(self.master);scope=worlds.context()
        if worlds.transitioning(): raise ValueError("terminal world transitioning")
        root=worlds.world_root(scope["worldId"])
        delivery_pending=None
        if release.present(root):
            # Read-only while independent engine is running. A concurrent
            # checkpoint/SQLite publication can fail closed; retry later.
            store=WorldStore(root,readonly=True)
            try:
                store.db.execute("BEGIN")
                body=release.guard(root,store.db)
                if body.get("kind") not in ("independent_release",release.IN_TRANSIT) or body.get("intent")!=self.value or body["role"]!=self.role or body["localPublic"]!=self.pins[self.owner].hex() or body["peerPublic"]!=self.pins[self.remote].hex():
                    raise ValueError("terminal release binding")
                phase,proof=body["phase"],body["localReceipt"]
                if body["kind"]==release.IN_TRANSIT:
                    delivery_pending=release.delivery_record(root,body) is None
            finally: store.close()
            released=True
        else:
            def read(store,scope):
                value,m,data,role,row=offline.record(store,self.id,self.key,self.pins,scope)
                if value!=self.value or role!=self.role:
                    raise ValueError("terminal record binding")
                return row[4]
            fence.with_stopped_active(self.master,read)
            info=offline.inspect(self.master,self.id,self.key,self.pins,confirm=self.confirm)
            phase,proof=info["phase"],info["receipt"]
            released=not info["quarantined"]
        if worlds.transitioning() or worlds.context()!=scope: raise ValueError("terminal world changed")
        if phase=="staged": proof=None
        elif phase in PHASES[self.role]: offline.verify(self.value,phase,proof,self.pins)
        else: raise ValueError("terminal local phase")
        state={"phase":phase,"receipt":proof,"released":released}
        if delivery_pending is not None: state["deliveryPending"]=delivery_pending
        return state

    def authenticate(self,sock):
        owner,pub=self.trust.identify(sock.getpeercert(binary_form=True))
        if owner!=self.remote or pub!=self.pins[self.remote] or sock.selected_alpn_protocol()!=ALPN:
            raise ValueError("terminal TLS binding")

    def request(self):
        return {"kind":"terminal_query_v1","id":self.id,"digest":tx.digest(self.value)}

    def handle(self,sock):
        self.authenticate(sock)
        query=tls.receive(sock,LIMIT)
        if query=={**self.request(),"kind":"terminal_prepared_query_v1"}:
            # Read only: the remote owner has already signed the canonical
            # intent and staged this exact transaction locally.
            if self.role!="target": raise ValueError("terminal prepared role")
            state=self.state()
            proof=None
            if state["phase"]=="staged":
                info=offline.inspect(self.master,self.id,self.key,self.pins,confirm=self.confirm)
                if info["phase"]=="staged":
                    proof=info["prepared"]
                    offline.verify(self.value,"prepared",proof,self.pins)
            tls.send(sock,{**self.request(),"kind":"terminal_prepared_result_v1",
                           "receipt":proof},LIMIT)
            return
        if query!=self.request(): raise ValueError("terminal query binding")
        state=self.state()
        tls.send(sock,{**self.request(),"kind":"terminal_result_v1",
                       "phase":state["phase"],"receipt":state["receipt"]},LIMIT)

    def exchange(self,address,port,query):
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("terminal port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                tls.send(sock,query,LIMIT)
                return tls.receive(sock,LIMIT)

    def pull_prepared(self,address,port):
        if self.role!="source": raise ValueError("terminal prepared source only")
        result=self.exchange(address,port,{**self.request(),"kind":"terminal_prepared_query_v1"})
        if set(result)!={"kind","id","digest","receipt"} or result["kind"]!="terminal_prepared_result_v1" or result["id"]!=self.id or result["digest"]!=tx.digest(self.value):
            raise ValueError("terminal prepared response binding")
        proof=result["receipt"]
        if proof is not None: offline.verify(self.value,"prepared",proof,self.pins)
        return proof

    def pull(self,address,port):
        result=self.exchange(address,port,self.request())
        if set(result)!={"kind","id","digest","phase","receipt"} or result["kind"]!="terminal_result_v1" or result["id"]!=self.id or result["digest"]!=tx.digest(self.value):
            raise ValueError("terminal response binding")
        phase,proof=result["phase"],result["receipt"]
        if phase=="staged":
            if proof is not None: raise ValueError("terminal staged receipt")
        elif phase in PHASES[self.remote_role]:
            offline.verify(self.value,phase,proof,self.pins)
        else: raise ValueError("terminal remote phase")
        return result

    def acknowledge_delivery(self,proof):
        worlds=Worlds(self.master);scope=worlds.context()
        if worlds.transitioning(): raise ValueError("terminal world transitioning")
        root=worlds.world_root(scope["worldId"])
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            body=release.guard(root,store.db)
            if body.get("kind")!=release.IN_TRANSIT or body.get("intent")!=self.value or body["role"]!="source" or worlds.context()!=scope or worlds.transitioning():
                raise ValueError("terminal delivery scope")
            release.record_delivery(root,body,proof)
        finally: store.close()

    def tick(self,address=None,port=None,*,auto_export=False,resume_in_transit=False):
        """Local owner tick. Network failures never invent a decision."""
        if type(auto_export) is not bool or type(resume_in_transit) is not bool: raise ValueError("terminal owner flags")
        if resume_in_transit and self.role!="source": raise ValueError("terminal in-transit source only")
        state=self.state()
        if not state["released"]:
            # Reconcile local durable witness or source timeout before dial.
            offline.reconcile(self.master,self.id,self.key,self.pins,confirm=self.confirm)
            state=self.state()
            # Terminal proof already committed locally is sufficient to
            # finish release, even if the peer has disappeared meanwhile.
            if state["phase"]!="staged":
                recovered=release.recover_terminal_release(self.master,self.id,self.key,self.pins,
                    confirm=self.confirm,resume_in_transit=resume_in_transit)
                if recovered is not None: state=self.state()
        if address is None: return state
        if state["released"]:
            if state.get("deliveryPending"):
                try: remote=self.pull(address,port)
                except (OSError,EOFError): return state
                if remote["phase"]=="imported": self.acknowledge_delivery(remote["receipt"])
                return self.state()
            return state
        if auto_export and self.role=="source" and state["phase"]=="staged":
            try: prepared=self.pull_prepared(address,port)
            except (OSError,EOFError): return state
            if prepared is not None:
                # Local explicit authorization only. apply rechecks the
                # immutable deadline and retained decision under its locks.
                offline.apply(self.master,self.id,self.key,self.pins,prepared,confirm=self.confirm)
            return self.state()
        try: remote=self.pull(address,port)
        except (OSError,EOFError): return state
        phase,proof=remote["phase"],remote["receipt"]
        if self.role=="target" and phase in ("exported","aborted"):
            offline.reconcile(self.master,self.id,self.key,self.pins,confirm=self.confirm,peer_receipt=proof)
            release.release(self.master,self.id,self.key,self.pins,proof,confirm=self.confirm)
        elif self.role=="source" and state["phase"]=="exported" and phase=="imported":
            release.release(self.master,self.id,self.key,self.pins,proof,confirm=self.confirm)
        return self.state()

class Listener:
    """Single bounded read-only request at a time, no remote mutation."""
    def __init__(self,endpoint,address,port,*,peer_address=None):
        self.endpoint=endpoint;self.stop=threading.Event()
        # A configured delivery pair already has an exact LAN endpoint.
        # Reject other IPs before spending TLS/SQLite work; still require
        # certificate pins and signatures, since IP is not identity.
        self.peer_address=peer.private_endpoint(peer_address,endpoint.network) if peer_address is not None else None
        self.sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        try:
            # Permit a stopped single listener to rebind after its TLS
            # connections drain; never use SO_REUSEPORT or concurrent listeners.
            self.sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            self.sock.bind((peer.private_endpoint(address,endpoint.network),port))
            self.sock.listen(2);self.sock.settimeout(.25)
        except BaseException:
            self.sock.close();raise
        self.port=self.sock.getsockname()[1]
    def serve(self):
        while not self.stop.is_set():
            try: raw,addr=self.sock.accept()
            except socket.timeout: continue
            except OSError:
                if self.stop.is_set(): return
                raise
            if self.peer_address is not None and addr[0]!=self.peer_address:
                raw.close();continue
            try:
                with raw:
                    peer.private_endpoint(addr[0],self.endpoint.network)
                    raw.settimeout(3)
                    with self.endpoint.server_ctx.wrap_socket(raw,server_side=True) as secured:
                        self.endpoint.handle(secured)
            except (OSError,EOFError,ValueError,TypeError,KeyError,sqlite3.Error,RecursionError): pass
    def close(self):
        self.stop.set();self.sock.close()

def main():
    import ipaddress
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("master","identity-root","intent","peer-cert"):
        p.add_argument("--"+arg,type=Path,required=True)
    for arg in ("network","address","peer-address","confirm"):
        p.add_argument("--"+arg,required=True)
    for arg in ("port","peer-port"):
        p.add_argument("--"+arg,type=int,required=True)
    p.add_argument("--seconds",type=int,default=120)
    a=p.parse_args()
    if not 1<=a.seconds<=600 or not 1<=a.port<=65535 or not 1<=a.peer_port<=65535: p.error("terminal bounds")
    offline.require_confirmation(a.confirm)
    if a.intent.stat().st_size>LIMIT or a.peer_cert.stat().st_size>8192: p.error("terminal input budget")
    e=Endpoint(a.master,a.identity_root,tls.Trust([a.peer_cert.read_text()]),json.loads(a.intent.read_text()),
               ipaddress.IPv4Network(a.network,strict=True),confirm=a.confirm)
    listener=Listener(e,a.address,a.port)
    worker=threading.Thread(target=listener.serve,daemon=True);worker.start()
    try:
        end=time.monotonic()+a.seconds
        while time.monotonic()<end:
            try: print(json.dumps(e.tick(a.peer_address,a.peer_port),sort_keys=True),flush=True)
            except (OSError,sqlite3.Error): pass
            time.sleep(1)
    finally:
        listener.close();worker.join(7)

if __name__=="__main__": main()
