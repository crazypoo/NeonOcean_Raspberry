"""Optional BLE-authorized TLS transport. Feeding remains BLE-only.
The radio main loop retains ownership of binding and the existing device/scene objects.
"""
import hashlib
import logging
import base64
import select
import shutil
import hmac
import http.server
import ipaddress
import json
import os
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
from .neonpack import strict_json
from .world_delta import validate as validate_world_delta
from .liveview_wire import validate as validate_live, LiveWireError, candidate, resolve_mdns

DEVICE_OPS=frozenset(("info","status","diagnostics","resource_status_v1","creatures","individual","lineage","companions","events","territories","relations","ocean_catalog","ocean_biomes","ocean_biome","food_web","food_web_extended","food_web_current","bootstrap_status","world_list","background_summary_v1","background_events_v1","observe_history_v1","world_delta","scale_roster_v1","observe_roster_v1","shared_status_v1","science_status","science_sources","science_evidence","science_candidates","science_knowledge","science_pack_status","science_auto_status","science_auto_sources","science_auto_knowledge","science_auto_candidates","science_auto_rules","science_auto_sync","mesh_status","mesh_announce","mesh_content_list","mesh_peers","mesh_content_reconcile","intelligence_status","intelligence_profile","intelligence_compare","intelligence_explain","product_status","product_backup_manifest","product_life_passport","product_diagnostics","product_experiment_preview","notify_status","notify_payload_preview"))
SCENE_OPS=frozenset(("shared_event_replay_v1","shared_layout_v1","shared_activity_v1","shared_encounter_history_v1","shared_history_v1","shared_lifecycle_v1","shared_control_v1","observe_camera_status_v1","list","get","export","population_catalog","population_list","population_receipt","bootstrap_preview","world_preview","world_setting","science_status","science_sources","science_evidence","science_candidates","science_knowledge","science_pack_status","science_auto_status","science_auto_sources","science_auto_knowledge","science_auto_candidates","science_auto_rules","science_auto_sync","mesh_status","mesh_announce","mesh_content_list","mesh_peers","mesh_content_reconcile","intelligence_status","intelligence_profile","intelligence_compare","intelligence_explain","product_status","product_backup_manifest","product_life_passport","product_diagnostics","product_experiment_preview","notify_status","notify_payload_preview"))
SCENE_WRITE_OPS=frozenset(("shared_layout_v1","shared_control_v1","observe_camera_v1","save","import","clone","patch","preview","activate","cancel_preview","delete","schedule","population_add","population_remove","population_policy","population_companion","population_expand","bootstrap_confirm","world_create","world_switch","world_rename","world_archive","world_restore","world_background","world_setting","universe_initialize","universe_retry","science_source_register","science_source_revoke","science_evidence_stage","science_candidate_stage","science_candidate_review","science_auto_pause","science_auto_resume","science_auto_run","science_auto_sync_peer","science_auto_sync_discover","science_auto_source_pause","science_auto_source_resume","science_auto_source_policy_refresh","science_auto_record_withdraw","science_auto_candidate_activate","science_auto_candidate_rollback","mesh_configure","mesh_content_advertise","mesh_content_revoke","mesh_cache_sweep","mesh_peer_observe","mesh_peer_revoke","mesh_peer_sweep","notify_subscription_register","notify_subscription_toggle","notify_claim","notify_ack","notify_sync_outbox"))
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
    if not isinstance(raw,bytes) or not 0<len(raw)<=(MAX_WIRE if endpoint=="scene-write" else MAX_BODY):
        raise ValueError("command size")
    command=strict_json(raw)
    # Also rejects overflowing exponential literals, e.g. 1e9999.
    json.dumps(command,allow_nan=False)
    if endpoint=="live":
        return validate_live(command)
    if endpoint=="settings":
        if not isinstance(command,dict) or set(command) not in ({"kind"},{"kind","frame"}):
            raise ValueError("settings envelope")
        kind=command["kind"]
        if not isinstance(kind,str) or kind not in ("graphics","display-v2","render-v2","ecology","combat","mode","balance","lifetime","software-status"):
            raise ValueError("settings kind")
        if "frame" in command:
            frame=command["frame"]
            length={"graphics":9,"display-v2":8,"render-v2":8,"ecology":9,"combat":7,"mode":7,"balance":7,"lifetime":8}.get(kind)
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
        if payload["op"]=="shared_layout_v1" and set(payload)!={"op","worldId","worldEpoch","revision","rosterRevision","screens"}:
            raise ValueError("shared layout write envelope")
        if payload["op"]=="shared_control_v1" and set(payload)!={"op","worldId","worldEpoch","paused","revision"}:
            raise ValueError("shared control write envelope")
        if payload["op"]=="world_setting" and set(payload)!={"op","kind","frame","worldId","worldEpoch"}:
            raise ValueError("world setting write envelope")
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
    if command["op"]=="world_delta":
        validate_world_delta(command)
    if command["op"] in ("shared_history_v1","shared_activity_v1","shared_encounter_history_v1"):
        required={"op","worldId","worldEpoch"}
        allowed=required|{"before"}
        if command["op"]=="shared_encounter_history_v1" and command.get("includeBreeding") is True:
            allowed.add("includeBreeding")
        if command["op"]=="shared_encounter_history_v1" and command.get("includeInteractions") is True:
            allowed.add("includeInteractions")
        if command["op"]=="shared_encounter_history_v1" and command.get("includeContacts") is True:
            allowed.add("includeContacts")
            if command.get("includeContactSpecies") is True: allowed.add("includeContactSpecies")
        if not required<=set(command)<=allowed:
            raise ValueError("shared history read envelope")
    if command["op"]=="shared_lifecycle_v1" and set(command)!={"op","worldId","worldEpoch","id"}:
        raise ValueError("shared lifecycle read envelope")
    if command["op"]=="shared_event_replay_v1" and set(command) not in ({"op","worldId","worldEpoch"},{"op","worldId","worldEpoch","after"}):
        raise ValueError("shared replay read envelope")
    if command["op"]=="shared_layout_v1" and set(command)!={"op","worldId","worldEpoch"}:
        raise ValueError("shared layout read envelope")
    if command["op"]=="shared_control_v1" and set(command)!={"op","worldId","worldEpoch"}:
        raise ValueError("shared control read envelope")
    if command["op"]=="world_setting" and set(command)!={"op","kind"}:
        raise ValueError("world setting read envelope")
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
        self.detached=set()
    def issue(self,path,key,independent=False):
        now=self.clock()
        self.entries={p:e for p,e in self.entries.items() if e[2]>now}
        self.detached.intersection_update(self.entries)
        old=self.entries.get(path)
        if old and old[1]==key and self.independent(path)==independent:
            self.entries[path]=(old[0],key,now+600)
            return old[0]
        if old is None and len(self.entries)>=4:
            raise ValueError("ticket capacity")
        self.detached.discard(path)
        if independent: self.detached.add(path)
        token=secrets.token_bytes(32)
        self.entries[path]=(token,key,now+600)
        return token
    def resolve(self,token):
        now=self.clock()
        for path,(secret,key,expiry) in self.entries.items():
            if now<expiry and hmac.compare_digest(secret,token):
                return path,key
        raise ValueError("ticket invalid")
    def independent(self,path):
        return path in self.detached
    def disconnect(self,path):
        if not self.independent(path): self.revoke(path)
    def revoke(self,path):
        self.entries.pop(path,None)
        self.detached.discard(path)
    def revoke_identity(self,key):
        for path,entry in list(self.entries.items()):
            if entry[1]==key: self.revoke(path)

class BoundedHTTP(http.server.ThreadingHTTPServer):
    allow_reuse_address=True
    daemon_threads=True
    def __init__(self,*args,**kwargs):
        self.slots=threading.BoundedSemaphore(8)
        super().__init__(*args,**kwargs)
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request); return
        try: super().process_request(request,address)
        except BaseException:
            self.slots.release(); raise
    def process_request_thread(self,request,address):
        try: super().process_request_thread(request,address)
        finally: self.slots.release()
    def get_request(self):
        sock,address=super().get_request()
        sock.settimeout(3)
        return sock,address

class LAN:
    def __init__(self,runtime,dispatch,device_id=None):
        self.dispatch=dispatch
        self.tickets=Tickets()
        self.writes=WriteReceipts()
        self.closed=False
        self.publisher=None
        self.science_transport=None
        self.stream_slots=threading.BoundedSemaphore(2)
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
            protocol_version="HTTP/1.1"
            def log_message(self,*args):
                pass
            def do_GET(self):
                if self.path!="/v1/events":
                    self.send_error(404);return
                auth=self.headers.get("Authorization","")
                if not auth.startswith("Bearer ") or len(auth)!=71:
                    self.send_error(403);return
                try:
                    token=bytes.fromhex(auth[7:])
                    key=self.headers.get("Sec-WebSocket-Key","")
                    if (self.headers.get("Upgrade","").lower()!="websocket" or
                        "upgrade" not in [x.strip().lower() for x in self.headers.get("Connection","").split(",")] or
                        self.headers.get("Sec-WebSocket-Version")!="13" or len(base64.b64decode(key,validate=True))!=16):
                        raise ValueError("upgrade")
                    first=owner.dispatch(token,"events",{"op":"status"})
                except (ValueError,OSError,PermissionError):
                    self.send_error(403);return
                if not owner.stream_slots.acquire(blocking=False):
                    self.send_error(503);return
                try:
                    accept=base64.b64encode(hashlib.sha1((key+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
                    self.send_response(101)
                    self.send_header("Upgrade","websocket")
                    self.send_header("Connection","Upgrade")
                    self.send_header("Sec-WebSocket-Accept",accept)
                    self.end_headers()
                    self.close_connection=True
                    def frame(op,payload):
                        n=len(payload)
                        if n>MAX_REPLY: raise ValueError("frame size")
                        head=bytes([128|op,n]) if n<126 else bytes([128|op,126])+struct.pack("!H",n)
                        self.connection.sendall(head+payload)
                    def exact(n):
                        data=b""
                        while len(data)<n:
                            part=self.connection.recv(n-len(data))
                            if not part: raise OSError("closed")
                            data+=part
                        return data
                    last=None
                    until=time.monotonic()+60
                    current=first
                    while not owner.closed and time.monotonic()<until:
                        payload=json.dumps(current,separators=(",",":"),allow_nan=False).encode()
                        if payload!=last:
                            frame(1,payload);last=payload
                        if self.connection.pending() or select.select([self.connection],[],[],2)[0]:
                            a,b=exact(2)
                            if not a&128 or a&112 or not b&128 or (b&127)>125 or (a&15) not in (8,9,10):
                                frame(8,struct.pack("!H",1002));break
                            mask=exact(4);data=exact(b&127)
                            data=bytes(v^mask[i%4] for i,v in enumerate(data))
                            if a&15==8:
                                frame(8,data);break
                            if a&15==9: frame(10,data)
                        try: current=owner.dispatch(token,"events",{"op":"status"})
                        except ValueError: continue
                        except PermissionError:
                            frame(8,struct.pack("!H",1008));break
                    else:
                        frame(8,struct.pack("!H",1000))
                except (OSError,ValueError):
                    pass
                finally:
                    owner.stream_slots.release()
            def live_error(self,status,code,phase):
                logging.warning("LIVEVIEW request rejected phase=%s code=%s status=%d",phase,code,status)
                body=json.dumps({"error":code,"phase":phase}).encode()
                self.send_response(status)
                self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(body)))
                self.send_header("Connection","close")
                self.close_connection=True
                self.end_headers()
                self.wfile.write(body)
            def do_POST(self):
                live=self.path=="/v1/live"
                phase="request"
                if live: logging.info("LIVEVIEW HTTP request received")
                try:
                    if self.path not in ("/v1/device","/v1/scene","/v1/scene-write","/v1/resource-data","/v1/settings","/v1/live"):
                        self.send_error(404);return
                    length=int(self.headers.get("Content-Length","0"))
                    endpoint=self.path.split("/")[-1]
                    maximum=MAX_CHUNK+8 if endpoint=="resource-data" else MAX_WIRE
                    if not 0<length<=maximum or self.headers.get("Transfer-Encoding"):
                        raise ValueError("length")
                    auth=self.headers.get("Authorization","")
                    if not auth.startswith("Bearer ") or len(auth)!=71:
                        if live: self.live_error(403,"authorization_required","authorization")
                        else: self.send_error(403)
                        return
                    token=bytes.fromhex(auth[7:])
                    raw=self.rfile.read(length)
                    if len(raw)!=length:
                        raise ValueError("short body")
                    phase="validation"
                    cmd=parse_chunk(raw) if endpoint=="resource-data" else validate_request(endpoint,raw)
                    if live:
                        phase=cmd["op"]
                        if phase!="poll": logging.info("LIVEVIEW validated op=%s",phase)
                        if phase!="capabilities":
                            cmd["_remote"]=self.client_address[0]
                            cmd["_local"]=self.connection.getsockname()[0]
                    if live and phase=="ice" and cmd["candidate"] is not None:
                        owner.dispatch(token,"live",{"op":"check_ice","sessionId":cmd["sessionId"],"_remote":cmd["_remote"],"_local":cmd["_local"]})
                        cmd["candidate"]=candidate(cmd["candidate"],cmd["_remote"],resolve_mdns)
                    result=owner.dispatch(token,endpoint,cmd)
                    if live and phase!="poll": logging.info("LIVEVIEW completed op=%s",phase)
                    body=json.dumps(result,separators=(",",":"),allow_nan=False).encode()
                    if len(body)>MAX_REPLY:
                        raise ValueError("reply too large")
                    self.send_response(200)
                    self.send_header("Content-Type","application/json")
                    self.send_header("Content-Length",str(len(body)))
                    self.send_header("Connection","close")
                    self.close_connection=True
                    self.end_headers()
                    self.wfile.write(body)
                except LiveWireError as exc:
                    if live: self.live_error(400,exc.code,phase)
                    else: self.send_error(503)
                except PermissionError:
                    if live: self.live_error(403,"authorization_or_session_denied",phase)
                    else: self.send_error(403)
                except TimeoutError:
                    if live: self.live_error(503,"dispatch_timeout",phase)
                    else: self.send_error(503)
                except (ValueError,OSError):
                    if live: self.live_error(503,"request_failed",phase)
                    else: self.send_error(503)
        self.server=BoundedHTTP(("0.0.0.0",0),Handler)
        self.server.socket=context.wrap_socket(self.server.socket,server_side=True,do_handshake_on_connect=False)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        # SciencePack transport is a separate, read-only TLS surface.  It is
        # started only in the production world-root session; unit/test LAN
        # instances without that environment keep the existing surface only.
        science_root=os.environ.get("NEONOCEAN_WORLD_ROOT")
        if science_root and os.environ.get("NEONOCEAN_SCIENCE_AUTO","1")!="0" and os.environ.get("NEONOCEAN_MESH","1")!="0" and os.environ.get("NEONOCEAN_SCIENCE_TRANSPORT","1")!="0":
            try:
                from .science_transport import ScienceTransportServer
                self.science_transport=ScienceTransportServer(science_root)
            except (OSError,ValueError,subprocess.SubprocessError) as exc:
                logging.warning("SCIENCE transport unavailable type=%s",type(exc).__name__)
        # Avahi is optional; BLE-advertised IPv4 remains the fallback.
        if device_id and shutil.which("avahi-publish-service"):
            try:
                self.publisher=subprocess.Popen(["avahi-publish-service","NeonOcean-"+str(device_id),"_neonocean._tcp",str(self.server.server_port),"v=1"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            except OSError: pass
    def ticket(self,path,key,independent=False):
        ip=local_ip()
        return struct.pack("!B4sH",1,ip.packed,self.server.server_port)+self.pin+self.tickets.issue(path,key,independent)
    def close(self):
        self.closed=True
        if self.science_transport is not None:
            try: self.science_transport.close()
            except (OSError,ValueError): pass
            self.science_transport=None
        if self.publisher:
            self.publisher.terminate()
            try: self.publisher.wait(timeout=2)
            except subprocess.TimeoutExpired: self.publisher.kill(); self.publisher.wait()
        self.server.shutdown()
        self.server.server_close()
