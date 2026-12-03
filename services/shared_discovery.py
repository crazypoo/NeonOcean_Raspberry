"""Discovery is untrusted. Nothing discovered here authorizes a connection."""
import ipaddress
import os
import re
import selectors
import shutil
import socket
import subprocess
import time
from . import shared_contract as w

NETWORKS=tuple(ipaddress.IPv4Network(x) for x in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
MAX_OUTPUT=32768
MAX_CANDIDATES=16

def private_ipv4(value):
    try: ip=ipaddress.IPv4Address(value)
    except (ValueError,TypeError): return False
    return any(ip in net for net in NETWORKS)

TERMINAL_SERVICE="_neonterminal._tcp"

def parse(raw,network,*,terminal=False):
    service=TERMINAL_SERVICE if terminal else w.SERVICE
    role="terminal_query" if terminal else "guest_observe"
    if not isinstance(raw,bytes) or len(raw)>MAX_OUTPUT or not isinstance(network,ipaddress.IPv4Network) or not private_ipv4(str(network.network_address)) or not private_ipv4(str(network.broadcast_address)):
        raise ValueError("shared discovery bounds")
    rows={}
    for line in raw.decode("utf-8","strict").splitlines():
        # avahi-browse -p: resolved rows; escaped instance names are never used.
        fields=line.split(";",9)
        if len(fields)!=10 or fields[0]!="=" or fields[2]!="IPv4" or fields[4]!=service or fields[5]!="local":
            continue
        ip=fields[7]
        if not private_ipv4(ip) or ipaddress.IPv4Address(ip) not in network or not re.fullmatch(r"[0-9]{1,5}",fields[8]):
            continue
        if ipaddress.IPv4Address(ip) in (network.network_address,network.broadcast_address):
            continue
        port=int(fields[8])
        if not 1<=port<=65535: continue
        if fields[9] not in (f'"role={role}" "v=1"',f'"v=1" "role={role}"'):
            continue
        rows[(ip,port)]={"address":ip,"port":port}
        if len(rows)>=MAX_CANDIDATES: break
    return [rows[k] for k in sorted(rows)]

def browse(network,timeout=3,*,terminal=False):
    if not shutil.which("avahi-browse"): return []
    proc=subprocess.Popen(["avahi-browse","-rpt",TERMINAL_SERVICE if terminal else w.SERVICE],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    output=bytearray()
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout,selectors.EVENT_READ)
            deadline=time.monotonic()+timeout
            while time.monotonic()<deadline:
                events=selector.select(max(0,deadline-time.monotonic()))
                if not events: break
                data=os.read(proc.stdout.fileno(),4096)
                if not data: break
                output.extend(data)
                if len(output)>MAX_OUTPUT: return []
        if proc.poll() is None:
            try: proc.wait(timeout=0.1)
            except subprocess.TimeoutExpired: return []
        if proc.returncode!=0: return []
        return parse(bytes(output),network,terminal=terminal)
    finally:
        if proc.poll() is None: proc.kill()
        proc.wait(timeout=1)
        proc.stdout.close()

def publish(port,*,terminal=False):
    if type(port) is not int or not 1<=port<=65535: raise ValueError("shared port")
    if not shutil.which("avahi-publish-service"): return None
    # Random instance per process; no stable identity or aquarium metadata.
    txt=["role=terminal_query","v=1"] if terminal else [key+"="+value for key,value in w.discovery().items()]
    return subprocess.Popen(["avahi-publish-service",("NeonTerminal-" if terminal else "NeonShare-")+w.challenge()[:12],TERMINAL_SERVICE if terminal else w.SERVICE,str(port),*txt],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

class Publisher:
    """Best-effort Avahi advertisement with bounded retries; never grants trust."""
    def __init__(self,port,*,clock=time.monotonic):
        self.port=port;self.clock=clock;self.child=None;self.next_attempt=0
    def close(self):
        child=self.child
        if child is None: return
        try:
            if child.poll() is None:
                child.terminate()
                try: child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    child.kill();child.wait(timeout=2)
            else: child.wait(timeout=0)
        except (OSError,subprocess.SubprocessError):
            # Do not spawn another instance if the old one cannot be reaped.
            return
        self.child=None
    def tick(self):
        if self.child is not None and self.child.poll() is None: return
        now=self.clock()
        if now<self.next_attempt: return
        self.next_attempt=now+10
        self.close()
        if self.child is not None: return
        try: self.child=publish(self.port)
        except (OSError,ValueError,subprocess.SubprocessError): pass
