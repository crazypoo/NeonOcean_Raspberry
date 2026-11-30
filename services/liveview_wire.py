"""V1 experimental receive-only H264 signaling. No network or GI imports."""
import ipaddress
import re
import uuid

MAX_SDP = 12000
NETWORKS = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))

def private_ipv4(value):
    try:
        ip = ipaddress.IPv4Address(value)
    except (ValueError, TypeError):
        raise ValueError("invalid IPv4") from None
    if not any(ip in network for network in NETWORKS):
        raise ValueError("non-LAN IPv4")
    return str(ip)

def session_id(value):
    if not isinstance(value,str) or str(uuid.UUID(value)) != value:
        raise ValueError("invalid session id")
    return value

def candidate(value, address=None):
    if not isinstance(value,str) or not 0 < len(value) <= 1024 or not value.isascii() or any(c in value for c in "\r\n\x00"):
        raise ValueError("candidate size")
    p=value.split()
    if len(p)<8 or not p[0].startswith("candidate:") or not p[0][10:] or p[1]!="1" or p[2].lower()!="udp" or p[6:8]!=["typ","host"]:
        raise ValueError("only UDP host component 1")
    if not p[3].isdigit() or not 0<int(p[3])<=4294967295 or not p[5].isdigit() or not 1<=int(p[5])<=65535:
        raise ValueError("candidate numbers")
    ip=private_ipv4(p[4])
    if address is not None and ip!=private_ipv4(address):
        raise ValueError("candidate differs from authenticated TLS peer")
    # Accept only harmless standard extensions; no related/remote addresses.
    tail=p[8:]
    if len(tail)%2 or any(tail[i] not in ("generation","network-id","network-cost","ufrag") for i in range(0,len(tail),2)):
        raise ValueError("candidate extensions")
    return value

def offer_payload(sdp):
    if not isinstance(sdp,str) or not 0<len(sdp.encode("utf-8"))<=MAX_SDP or not sdp.isascii() or "\x00" in sdp:
        raise ValueError("SDP size")
    lines=sdp.splitlines()
    if len(lines)>160 or any(len(x)>1024 for x in lines):
        raise ValueError("SDP bounds")
    media=[x for x in lines if x.startswith("m=")]
    if len(media)!=1:
        raise ValueError("one video media only")
    m=media[0].split()
    if len(m)<4 or m[:3]!=["m=video","9","UDP/TLS/RTP/SAVPF"]:
        raise ValueError("video DTLS only")
    if lines.count("a=recvonly")!=1 or any(x in lines for x in ("a=sendrecv","a=sendonly","a=inactive")) or "a=rtcp-mux" not in lines:
        raise ValueError("receive only and RTCP mux required")
    if any(x.startswith(("a=candidate:","a=remote-candidates:","a=crypto:","a=ice-lite","a=ice-mismatch")) for x in lines):
        raise ValueError("use separately validated trickle ICE")
    if any(x.startswith("c=") and x!="c=IN IP4 0.0.0.0" for x in lines):
        raise ValueError("non-placeholder connection")
    if any(x.startswith("a=rtcp:") and x!="a=rtcp:9 IN IP4 0.0.0.0" for x in lines):
        raise ValueError("non-placeholder RTCP")
    fps=[x for x in lines if x.startswith("a=fingerprint:")]
    if len(fps)!=1 or not re.fullmatch(r"a=fingerprint:sha-256 (?:[0-9A-Fa-f]{2}:){31}[0-9A-Fa-f]{2}",fps[0]):
        raise ValueError("SHA256 DTLS fingerprint required")
    if lines.count("a=setup:actpass")!=1:
        raise ValueError("DTLS setup")
    for pt in m[3:]:
        if not pt.isdigit() or not 96<=int(pt)<=127:
            continue
        if "a=rtpmap:"+pt+" H264/90000" not in lines:
            continue
        formats=[x.split(" ",1)[1] for x in lines if x.startswith("a=fmtp:"+pt+" ")]
        if len(formats)!=1:
            continue
        params=dict(p.strip().split("=",1) for p in formats[0].split(";") if "=" in p)
        if params.get("packetization-mode")=="1" and params.get("profile-level-id","").lower() in ("42e01f","42e015","42e016","42e01e","42e00d","42c01f","42001f"):
            return int(pt)
    raise ValueError("no supported H264 profile")

def validate(command):
    if not isinstance(command,dict) or type(command.get("version")) is not int or command["version"]!=1:
        raise ValueError("live protocol version")
    op=command.get("op")
    if not isinstance(op,str):
        raise ValueError("live operation")
    fields={"capabilities":set(),"offer":{"sessionId","sdp"},"ice":{"sessionId","sequence","candidate"},
            "poll":{"sessionId"},"stop":{"sessionId"}}
    if op not in fields or set(command)!={"op","version"}|fields[op]:
        raise ValueError("live envelope")
    if op!="capabilities":
        session_id(command["sessionId"])
    if op=="offer":
        offer_payload(command["sdp"])
    if op=="ice":
        seq=command["sequence"]
        if type(seq) is not int or not 1<=seq<=64:
            raise ValueError("candidate sequence")
        if command["candidate"] is not None:
            candidate(command["candidate"])
    return command
