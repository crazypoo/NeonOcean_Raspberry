"""Opt-in peer TLS transport. No phone ticket, no ecology write endpoint."""
import hashlib
import json
import socket
import ssl
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from . import shared_contract as w, shared_identity as c, shared_handshake as h

def certificate(root):
    key,peer,pub=c.device(root)
    root=key.parent
    path=root/"device-cert.pem"
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            target=Path(tmp)/"cert"
            c.run(["req","-new","-x509","-key",str(key),"-subj","/CN="+peer,"-days","3650",
                   "-addext","basicConstraints=critical,CA:TRUE","-addext","keyUsage=critical,digitalSignature,keyCertSign",
                   "-addext","extendedKeyUsage=serverAuth,clientAuth","-out",str(target)])
            import os
            try: os.link(target,path)
            except FileExistsError: pass
    import stat
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_size>8192 or st.st_mode&0o022: raise ValueError("shared certificate permissions")
    pem=path.read_text()
    der=ssl.PEM_cert_to_DER_cert(pem)
    if cert_key(pem)!=pub: raise ValueError("certificate identity mismatch")
    return key,peer,pub,path,der

def cert_key(pem):
    if not isinstance(pem,str) or len(pem)>8192: raise ValueError("shared certificate")
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"cert"
        path.write_text(pem)
        key=c.run(["x509","-in",str(path),"-pubkey","-noout"])
        p=Path(tmp)/"pub";p.write_bytes(key)
        der=c.run(["pkey","-pubin","-in",str(p),"-outform","DER"])
    if len(der)!=44 or not der.startswith(c.DER_PREFIX): raise ValueError("shared certificate key")
    return der[12:]

class Trust:
    def __init__(self,certificates):
        if not isinstance(certificates,list) or not 1<=len(certificates)<=w.MAX_PEERS:
            raise ValueError("shared trust capacity")
        self.pins={};self.certificates={}
        for pem in certificates:
            key=cert_key(pem);peer=w.identity(key)
            der=ssl.PEM_cert_to_DER_cert(pem)
            if peer in self.pins: raise ValueError("duplicate shared peer")
            self.pins[peer]=key.hex()
            self.certificates[peer]=(hashlib.sha256(der).digest(),pem)
    def identify(self,der):
        digest=hashlib.sha256(der).digest()
        for peer,(pin,_) in self.certificates.items():
            if digest==pin: return peer,bytes.fromhex(self.pins[peer])
        raise ValueError("unknown TLS peer certificate")

def context(root,trust,server):
    key,peer,pub,cert,_=certificate(root)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_3
    ctx.check_hostname=False # exact pinned certificate AND signed identity checked instead
    ctx.verify_mode=ssl.CERT_REQUIRED
    ctx.load_cert_chain(str(cert),str(key))
    ctx.load_verify_locations(cadata="\n".join(pem for _,pem in trust.certificates.values()))
    ctx.options|=ssl.OP_NO_TICKET
    return ctx,(key,peer,pub)

def exact(sock,n,deadline):
    out=bytearray()
    while len(out)<n:
        remaining=deadline-time.monotonic()
        if remaining<=0: raise TimeoutError("shared read deadline")
        sock.settimeout(remaining)
        part=sock.recv(n-len(out))
        if not part: raise EOFError("shared closed")
        out.extend(part)
    return bytes(out)

def receive(sock,limit=w.MAX_FRAME_BYTES,timeout=3):
    deadline=time.monotonic()+timeout
    n=struct.unpack("!I",exact(sock,4,deadline))[0]
    if not 1<=n<=limit: raise ValueError("shared frame size")
    def pairs(items):
        result={}
        for k,v in items:
            if k in result: raise ValueError("duplicate shared key")
            result[k]=v
        return result
    def invalid(_): raise ValueError("nonfinite shared JSON")
    value=json.loads(exact(sock,n,deadline),object_pairs_hook=pairs,parse_constant=invalid)
    if not isinstance(value,dict): raise ValueError("shared object")
    json.dumps(value,allow_nan=False)
    return value

def send(sock,value,limit=w.MAX_FRAME_BYTES):
    data=json.dumps(value,separators=(",",":"),allow_nan=False).encode()
    if not 1<=len(data)<=limit: raise ValueError("shared frame size")
    sock.settimeout(3)
    sock.sendall(struct.pack("!I",len(data))+data)

def hello(peer,nonce,local_offer):
    return {"kind":"hello","peer":peer,"nonce":nonce,"offer":local_offer}

def check_hello(value,peer):
    if set(value)!={"kind","peer","nonce","offer"} or value["kind"]!="hello" or value["peer"]!=peer or not w.hex64(value["nonce"]):
        raise ValueError("shared hello")
    w.validate_offer(value["offer"])

def proof(value):
    if set(value)!={"kind","signature"} or value["kind"]!="proof" or not isinstance(value["signature"],str) or len(value["signature"])!=128:
        raise ValueError("shared proof")
    raw=bytes.fromhex(value["signature"])
    if len(raw)!=64: raise ValueError("shared signature")
    return raw

def handshake(sock,local,trust,gate,*,initiator,enabled,local_offer=None):
    if enabled is not True: raise ValueError("shared disabled")
    peer,pub=trust.identify(sock.getpeercert(binary_form=True))
    key,local_id,_=local
    if peer==local_id: raise ValueError("self connection")
    local_offer=w.offer() if local_offer is None else w.validate_offer(local_offer)
    nonce=gate.issue(peer)
    if initiator:
        send(sock,hello(local_id,nonce,local_offer));remote=receive(sock)
    else:
        remote=receive(sock);check_hello(remote,peer);send(sock,hello(local_id,nonce,local_offer))
    check_hello(remote,peer)
    agreed=w.negotiate(local_offer,remote["offer"])
    a,b=(local_id,peer) if initiator else (peer,local_id)
    na,nb=(nonce,remote["nonce"]) if initiator else (remote["nonce"],nonce)
    sig=c.sign(key,w.transcript(a,b,na,nb,local_id,agreed))
    if initiator:
        send(sock,{"kind":"proof","signature":sig.hex()});remote_proof=proof(receive(sock))
    else:
        remote_proof=proof(receive(sock))
    result=h.authenticate(gate,enabled=enabled,pins=trust.pins,peer=peer,public_key=pub,local_id=local_id,local_nonce=nonce,peer_nonce=remote["nonce"],peer_offer=remote["offer"],signature=remote_proof,initiator=initiator,local_offer=local_offer)
    if result is None: raise ValueError("shared proof rejected")
    if not initiator: send(sock,{"kind":"proof","signature":sig.hex()})
    return result
