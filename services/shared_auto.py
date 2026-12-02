"""Experimental autonomous shared observation sessions, without phone involvement.
Explicitly configured trusted certificates and a private LAN are required.
No automatic production supervisor installation and no ecological writes."""
import argparse
import ipaddress
import json
import socket
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from . import shared_contract as w, shared_tls as tls, shared_discovery as dns
from . import shared_runtime as runtime, shared_peer as peer, shared_session as session
from .neonpack import strict_json

def read_policy(path):
    if path.stat().st_size>32768: raise ValueError("shared policy size")
    raw=path.read_bytes()
    if len(raw)>32768: raise ValueError("shared policy size")
    value=strict_json(raw)
    if not isinstance(value,dict) or set(value)!={"enabled","address","network","port","certificates"} or type(value["enabled"]) is not bool:
        raise ValueError("shared policy")
    net=ipaddress.IPv4Network(value["network"],strict=True)
    if not dns.private_ipv4(str(net.network_address)) or not dns.private_ipv4(str(net.broadcast_address)): raise ValueError("shared private LAN")
    address=peer.private_endpoint(value["address"],net)
    port=value["port"]
    certs=value["certificates"]
    if type(port) is not int or not 1<=port<=65535 or not isinstance(certs,list) or not 1<=len(certs)<=w.MAX_PEERS or any(not isinstance(x,str) or len(x)>8192 for x in certs):
        raise ValueError("shared policy limits")
    return value,address,net

class Auto:
    def __init__(self,root,policy,master,repo):
        self.root=Path(root);self.policy=Path(policy);self.master=Path(master);self.repo=Path(repo)
        self.server=None;self.listener=None;self.outbound=None;self.context=None
        self.fence=None;self.next_scan=0;self.cooldown={};self.cursor=0
    def close(self):
        server=self.server
        self.server=None;self.fence=None;self.cooldown.clear()
        if server is not None: server.close()
        for worker in (self.listener,self.outbound):
            if worker is not None: worker.join(timeout=6)
        self.listener=None;self.outbound=None
    def open(self,policy,address,net,committed):
        trust=tls.Trust(policy["certificates"])
        self.context,self.identity=tls.context(self.root,trust,False)
        self.server=peer.Server(self.root,trust,address,net,committed["descriptor"],policy["port"],ordered=True)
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
            secured.do_handshake()
            remote_id,_=server.trust.identify(secured.getpeercert(binary_form=True))
            if identity[1]>=remote_id: return
            with server.lock:
                server.sessions.expire()
                if remote_id in server.sessions.rows: return
            proof=tls.handshake(secured,identity,server.trust,server.gate,initiator=True,enabled=True)
            limit=proof["agreed"]["maxFrameBytes"]
            other=peer.exchange(secured,server.descriptor,limit,True)
            ready=tls.receive(secured,limit)
            if set(ready)!={"kind","session","lease","ecologyWrites"} or ready["kind"]!="ready" or not w.hex64(ready["session"]) or ready["lease"]!=proof["agreed"]["leaseSeconds"] or ready["ecologyWrites"] is not False:
                raise ValueError("shared ready")
            with server.lock:
                if server.stop.is_set(): return
                local_token=server.sessions.admit(proof,server.descriptor,other)
            seq=0
            while not server.stop.is_set():
                seq+=1
                tls.send(secured,{"kind":"heartbeat","session":ready["session"],"sequence":seq},limit)
                if tls.receive(secured,limit)!={"kind":"ack","sequence":seq}: raise ValueError("shared ack")
                with server.lock:
                    if not server.sessions.heartbeat(remote_id,local_token,seq): return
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
            cfg,address,net=read_policy(self.policy)
            if not cfg["enabled"]:
                self.close();return
            committed=runtime.active(self.master,self.repo)
            # Snapshot ID changes on every save; only scope and descriptor
            # changes invalidate the session, not normal simulation progress.
            fence=(cfg,committed["scope"],committed["descriptor"])
            if self.fence!=fence or self.listener is None or not self.listener.is_alive():
                self.close();self.open(cfg,address,net,committed);self.fence=fence
            now=time.monotonic()
            if now<self.next_scan or (self.outbound is not None and self.outbound.is_alive()): return
            self.next_scan=now+5
            server=self.server
            candidates=dns.browse(net)
            self.cooldown={k:v for k,v in self.cooldown.items() if v>now}
            if len(self.cooldown)>=32: return
            # One outbound attempt per scan; rotate candidates rather than
            # repeatedly picking the lexically first untrusted endpoint.
            for row in candidates[self.cursor%len(candidates):]+candidates[:self.cursor%len(candidates)] if candidates else []:
                endpoint=(row["address"],row["port"])
                if endpoint==(address,server.port) or endpoint in self.cooldown: continue
                self.cooldown[endpoint]=now+20;self.cursor+=1
                self.outbound=threading.Thread(target=self.connect,args=(server,self.context,self.identity,*endpoint),daemon=True)
                self.outbound.start();break
        except (ValueError,OSError,sqlite3.Error,TypeError,KeyError,AttributeError,OverflowError,RecursionError,subprocess.SubprocessError):
            self.close()
    def status(self):
        if self.server is None: return {"state":"independent","members":0,"ecologyWrites":False}
        with self.server.lock:
            return {"state":"observation_only",**self.server.sessions.status()}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("root","policy","master","repo"): p.add_argument("--"+arg,type=Path,required=True)
    args=p.parse_args();owner=Auto(args.root,args.policy,args.master,args.repo)
    try:
        while True:
            owner.tick()
            print(json.dumps(owner.status(),separators=(",",":")),flush=True)
            time.sleep(2)
    except KeyboardInterrupt: pass
    finally: owner.close()

if __name__=="__main__": main()
