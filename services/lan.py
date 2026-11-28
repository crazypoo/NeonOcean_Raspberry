"""Optional BLE-authorized TLS transport. Feeding remains BLE-only.
The radio main loop retains ownership of binding and the existing device/scene objects.
"""
import hashlib
import hmac
import http.server
import ipaddress
import json
import secrets
import socket
import ssl
import struct
import subprocess
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path

DEVICE_OPS=frozenset(("info","status","diagnostics","creatures","individual","lineage","events","territories","relations"))
SCENE_OPS=frozenset(("list","get","export","population_catalog","population_list"))
SCENE_WRITE_OPS=frozenset(("save","import","clone","patch","preview","activate","cancel_preview","delete","schedule","population_add","population_remove"))
MAX_BODY=16384
MAX_WIRE=MAX_BODY+256
MAX_CHUNK=65536

def parse_chunk(raw):
    if not 9<=len(raw)<=MAX_CHUNK+8:
        raise ValueError("chunk size")
    sid,start=struct.unpack_from("<II",raw)
    if not sid:
        raise ValueError("transfer id")
    return sid,start,raw[8:]
MAX_REPLY=65535

def local_ip():
    # Route lookup only, no packet is sent. BLE-only fallback if no IPv4 route.
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.connect(("192.0.2.1",9))
        address=sock.getsockname()[0]
    ip=ipaddress.IPv4Address(address)
    if not ip.is_private or ip.is_loopback or ip.is_link_local:
        raise ValueError("no private IPv4 LAN route")
    return ip

def validate_request(endpoint,raw):
    command=json.loads(raw)
    if endpoint=="settings":
        if not isinstance(command,dict) or set(command) not in ({"kind"},{"kind","frame"}):
            raise ValueError("settings envelope")
        kind=command["kind"]
        if not isinstance(kind,str) or kind not in ("graphics","ecology","combat","software-status"):
            raise ValueError("settings kind")
        if "frame" in command:
            frame=command["frame"]
            length={"graphics":9,"ecology":9,"combat":7}.get(kind)
            if length is None or not isinstance(frame,str) or len(frame)!=length*2:
                raise ValueError("settings frame")
            command["frame"]=bytes.fromhex(frame)
            if len(command["frame"])!=length:
                raise ValueError("settings frame length")
        return command
    if endpoint=="scene-write":
        if not isinstance(command,dict) or set(command)!={"requestId","command"}:
            raise ValueError("write envelope")
        rid=command["requestId"]
        if not isinstance(rid,str) or str(uuid.UUID(rid))!=rid:
            raise ValueError("request id")
        payload=command["command"]
        if not isinstance(payload,dict) or not isinstance(payload.get("op"),str) or payload["op"] not in SCENE_WRITE_OPS:
            raise ValueError("write operation")
        if len(json.dumps(payload,separators=(",",":")).encode())>MAX_BODY:
            raise ValueError("command size")
        return command
    if len(raw)>MAX_BODY:
        raise ValueError("command size")
    if not isinstance(command,dict) or not isinstance(command.get("op"),str):
        raise ValueError("invalid command")
    allowed={"device":DEVICE_OPS,"scene":SCENE_OPS}.get(endpoint,())
    if command["op"] not in allowed:
        raise ValueError("LAN read-only operation")
    return command

class WriteReceipts:
    """In-process, bounded duplicate protection. Revision/engine UUID fence persists independently."""
    def __init__(self,limit=32):
        self.limit=limit
        self.entries=OrderedDict()
    def execute(self,identity,envelope,action):
        key=(identity,envelope["requestId"])
        fingerprint=hashlib.sha256(json.dumps(envelope["command"],sort_keys=True,separators=(",",":"),allow_nan=False).encode()).digest()
        if key in self.entries:
            old,reply=self.entries[key]
            if old!=fingerprint or reply is None:
                raise ValueError("request conflict or uncertain")
            return reply
        self.entries[key]=(fingerprint,None)
        while len(self.entries)>self.limit:
            self.entries.popitem(last=False)
        reply=action(envelope["command"])
        self.entries[key]=(fingerprint,reply)
        return reply

class Tickets:
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.entries={}
    def issue(self,path,key):
        now=self.clock()
        self.entries={p:e for p,e in self.entries.items() if e[2]>now}
        old=self.entries.get(path)
        if old and old[1]==key:
            self.entries[path]=(old[0],key,now+600)
            return old[0]
        if len(self.entries)>=4:
            raise ValueError("ticket capacity")
        token=secrets.token_bytes(32)
        self.entries[path]=(token,key,now+600)
        return token
    def resolve(self,token):
        now=self.clock()
        for path,(secret,key,expiry) in self.entries.items():
            if now<expiry and hmac.compare_digest(secret,token):
                return path,key
        raise ValueError("ticket invalid")
    def revoke(self,path):
        self.entries.pop(path,None)

class BoundedHTTP(http.server.HTTPServer):
    allow_reuse_address=True
    def get_request(self):
        sock,address=super().get_request()
        sock.settimeout(3)
        return sock,address

class LAN:
    def __init__(self,runtime,dispatch):
        self.dispatch=dispatch
        self.tickets=Tickets()
        self.writes=WriteReceipts()
        self.closed=False
        folder=Path(runtime)/"lan"
        folder.mkdir(mode=0o700,exist_ok=True)
        key,cert=folder/"key.pem",folder/"cert.pem"
        subprocess.run(["openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1","-nodes","-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=NeonOcean"],check=True,timeout=10,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        key.chmod(0o600)
        self.pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).digest()
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version=ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(cert,key)
        owner=self
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_POST(self):
                try:
                    if self.path not in ("/v1/device","/v1/scene","/v1/scene-write","/v1/resource-data","/v1/settings"):
                        self.send_error(404);return
                    length=int(self.headers.get("Content-Length","0"))
                    endpoint=self.path.split("/")[-1]
                    maximum=MAX_CHUNK+8 if endpoint=="resource-data" else MAX_WIRE
                    if not 0<length<=maximum or self.headers.get("Transfer-Encoding"):
                        raise ValueError("length")
                    auth=self.headers.get("Authorization","")
                    if not auth.startswith("Bearer ") or len(auth)!=71:
                        self.send_error(403);return
                    token=bytes.fromhex(auth[7:])
                    raw=self.rfile.read(length)
                    if len(raw)!=length:
                        raise ValueError("short body")
                    cmd=parse_chunk(raw) if endpoint=="resource-data" else validate_request(endpoint,raw)
                    result=owner.dispatch(token,endpoint,cmd)
                    body=json.dumps(result,separators=(",",":"),allow_nan=False).encode()
                    if len(body)>MAX_REPLY:
                        raise ValueError("reply too large")
                    self.send_response(200)
                    self.send_header("Content-Type","application/json")
                    self.send_header("Content-Length",str(len(body)))
                    self.send_header("Connection","close")
                    self.end_headers()
                    self.wfile.write(body)
                except PermissionError:
                    self.send_error(403)
                except (ValueError,OSError,TimeoutError):
                    self.send_error(503)
        self.server=BoundedHTTP(("0.0.0.0",0),Handler)
        self.server.socket=context.wrap_socket(self.server.socket,server_side=True,do_handshake_on_connect=False)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
    def ticket(self,path,key):
        ip=local_ip()
        return struct.pack("!B4sH",1,ip.packed,self.server.server_port)+self.pin+self.tickets.issue(path,key)
    def close(self):
        self.closed=True
        self.server.shutdown()
        self.server.server_close()
