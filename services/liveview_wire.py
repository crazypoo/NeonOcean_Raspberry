"""V1 experimental receive-only H264 signaling. No network or GI imports."""
import ipaddress
import re
import uuid
import subprocess
import shutil
from .liveview_h264 import Codec,parse_profile_level

MAX_SDP = 12000
NETWORKS = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))

def private_ipv4(value):
    try:
        ip = ipaddress.IPv4Address(value)
    except (ValueError, TypeError):
        raise LiveWireError("ice_invalid_ipv4") from None
    if not any(ip in network for network in NETWORKS):
        raise LiveWireError("ice_non_lan")
    return str(ip)

def session_id(value):
    try:
        valid=isinstance(value,str) and str(uuid.UUID(value))==value
    except (ValueError,TypeError):
        valid=False
    if not valid:
        raise LiveWireError("invalid_session_id")
    return value

class LiveWireError(ValueError):
    """Only fixed, non-secret diagnostic codes cross the wire."""
    def __init__(self, code):
        self.code=code
        super().__init__(code)

def is_mdns(value):
    return re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\.local\.?",value) is not None

def candidate(value, address=None, resolve=None):
    if not isinstance(value,str) or not 0 < len(value) <= 1024 or not value.isascii() or any(c in value for c in "\r\n\x00"):
        raise LiveWireError("ice_candidate_size")
    p=value.split()
    if len(p)<8 or not p[0].startswith("candidate:") or not p[0][10:] or p[1]!="1" or p[2].lower()!="udp" or p[6:8]!=["typ","host"]:
        raise LiveWireError("ice_host_udp_required")
    if not p[3].isdigit() or not 0<int(p[3])<=4294967295 or not p[5].isdigit() or not 1<=int(p[5])<=65535:
        raise LiveWireError("ice_candidate_numbers")
    if is_mdns(p[4]):
        if address is None:
            ip=None # syntactic check, resolution happens in bounded HTTP worker
        elif resolve is None:
            raise LiveWireError("ice_mdns_resolution_required")
        else:
            ip=private_ipv4(resolve(p[4]))
    else:
        ip=private_ipv4(p[4])
    if address is not None and ip!=private_ipv4(address):
        raise LiveWireError("ice_address_mismatch")
    # Accept only harmless standard extensions; no related/remote addresses.
    tail=p[8:]
    if len(tail)%2 or any(tail[i] not in ("generation","network-id","network-cost","ufrag") for i in range(0,len(tail),2)):
        raise LiveWireError("ice_candidate_extensions")
    if ip is not None and is_mdns(p[4]):
        p[4]=ip
        return " ".join(p)
    return value

def resolve_mdns(name):
    # No generic DNS, no shell, no remote/STUN fallback. A resolved candidate
    # must still equal the authenticated TLS peer's IPv4 address.
    if not is_mdns(name) or not shutil.which("avahi-resolve-host-name"):
        raise LiveWireError("ice_mdns_resolver_unavailable")
    try:
        result=subprocess.run(["avahi-resolve-host-name","-4","-n",name],
            capture_output=True,text=True,timeout=2,check=True)
        parts=result.stdout.split()
        if len(parts)!=2 or parts[0].rstrip(".").lower()!=name.rstrip(".").lower():
            raise ValueError("unexpected result")
        return private_ipv4(parts[1])
    except (OSError,ValueError,subprocess.SubprocessError):
        raise LiveWireError("ice_mdns_unresolved") from None

def offer_codecs(sdp):
    if not isinstance(sdp,str) or not 0<len(sdp.encode("utf-8"))<=MAX_SDP or not sdp.isascii() or "\x00" in sdp:
        raise LiveWireError("sdp_size")
    lines=sdp.splitlines()
    if len(lines)>160 or any(len(x)>1024 for x in lines):
        raise LiveWireError("sdp_bounds")
    media=[x for x in lines if x.startswith("m=")]
    if len(media)!=1:
        raise LiveWireError("sdp_single_video_required")
    m=media[0].split()
    if len(m)<4 or m[:3]!=["m=video","9","UDP/TLS/RTP/SAVPF"]:
        raise LiveWireError("sdp_dtls_video_required")
    if lines.count("a=recvonly")!=1 or any(x in lines for x in ("a=sendrecv","a=sendonly","a=inactive")) or "a=rtcp-mux" not in lines:
        raise LiveWireError("sdp_recvonly_rtcp_mux_required")
    if any(x.startswith(("a=candidate:","a=remote-candidates:","a=crypto:","a=ice-lite","a=ice-mismatch")) for x in lines):
        raise LiveWireError("sdp_embedded_ice_or_crypto")
    if any(x.startswith("c=") and x not in ("c=IN IP4 0.0.0.0","c=IN IP6 ::") for x in lines):
        raise LiveWireError("sdp_connection_address")
    if any(x.startswith("a=rtcp:") and x not in ("a=rtcp:9","a=rtcp:9 IN IP4 0.0.0.0","a=rtcp:9 IN IP6 ::") for x in lines):
        raise LiveWireError("sdp_rtcp_address")
    fps={x.lower() for x in lines if x.lower().startswith("a=fingerprint:")}
    if len(fps)!=1 or not re.fullmatch(r"a=fingerprint:sha-256 (?:[0-9A-Fa-f]{2}:){31}[0-9A-Fa-f]{2}",next(iter(fps))):
        raise LiveWireError("sdp_fingerprint_required")
    if {x for x in lines if x.startswith("a=setup:")}!={"a=setup:actpass"}:
        raise LiveWireError("sdp_setup_required")
    codecs=[]
    for pt in m[3:]:
        if not pt.isdigit() or not 96<=int(pt)<=127:
            continue
        if ("a=rtpmap:"+pt+" h264/90000") not in [x.lower() for x in lines]:
            continue
        formats=[x.split(" ",1)[1] for x in lines if x.startswith("a=fmtp:"+pt+" ")]
        if len(formats)!=1:
            continue
        params={k.strip().lower():v.strip().lower() for k,v in (p.strip().split("=",1) for p in formats[0].split(";") if "=" in p)}
        if params.get("packetization-mode")!="1":
            continue
        try:
            level=parse_profile_level(params.get("profile-level-id"))
        except ValueError:
            continue
        codecs.append(Codec(int(pt),params["profile-level-id"],level))
    if not codecs:
        raise LiveWireError("sdp_h264_profile_required")
    return codecs

def offer_payload(sdp):
    # Preserve existing SMPTE/test callers; aquarium chooses by required level.
    return offer_codecs(sdp)[0].payload

def answer_codec(sdp,payload):
    lines=sdp.splitlines()
    video=[line for line in lines if line.startswith("m=video ")]
    if len(video)!=1 or video[0].split()[1]=="0" or str(payload) not in video[0].split()[3:]:
        raise LiveWireError("live_answer_codec_or_direction")
    if "a=sendonly" not in lines or ("a=rtpmap:"+str(payload)+" h264/90000") not in [x.lower() for x in lines]:
        raise LiveWireError("live_answer_codec_or_direction")
    formats=[x.split(" ",1)[1] for x in lines if x.startswith("a=fmtp:"+str(payload)+" ")]
    if len(formats)!=1:
        raise LiveWireError("live_answer_level_missing")
    params={k.strip().lower():v.strip().lower() for k,v in (p.strip().split("=",1) for p in formats[0].split(";") if "=" in p)}
    if params.get("packetization-mode")!="1":
        raise LiveWireError("live_answer_packetization_invalid")
    if not params.get("profile-level-id"):
        raise LiveWireError("live_answer_level_missing")
    try:
        return Codec(payload,params["profile-level-id"],parse_profile_level(params["profile-level-id"]))
    except ValueError:
        raise LiveWireError("live_answer_level_invalid") from None

def validate(command):
    if not isinstance(command,dict) or type(command.get("version")) is not int or command["version"]!=1:
        raise LiveWireError("live_version")
    op=command.get("op")
    if not isinstance(op,str):
        raise LiveWireError("live_operation")
    fields={"capabilities":set(),"probe":{"profile"},"offer":{"sessionId","sdp"},"ice":{"sessionId","sequence","candidate"},
            "poll":{"sessionId"},"stop":{"sessionId"},"quality":{"sessionId","fps","bitrateKbps"}}
    if op not in fields:
        raise LiveWireError("live_envelope")
    required={"op","version"}|fields[op]
    optional={"source","encoder","profile"} if op=="offer" else set()
    if not required<=set(command)<=required|optional:
        raise LiveWireError("live_envelope")
    if op not in ("capabilities","probe"):
        session_id(command["sessionId"])
    if op=="probe" and command["profile"] not in ("low","standard"):
        raise LiveWireError("live_capture_profile")
    if op=="offer":
        offer_payload(command["sdp"])
        source=command.get("source","test")
        if source not in ("test","aquarium"):
            raise LiveWireError("live_source")
        if source=="test" and set(command)&{"encoder","profile"}:
            raise LiveWireError("live_test_fixed_profile")
        if source=="aquarium" and (command.get("encoder","auto") not in ("auto","v4l2","software") or command.get("profile","low") not in ("low","standard")):
            raise LiveWireError("live_capture_profile")
    if op=="quality":
        if type(command["fps"]) is not int or command["fps"] not in (3,5,10) or type(command["bitrateKbps"]) is not int or not 150<=command["bitrateKbps"]<=700:
            raise LiveWireError("live_quality")
    if op=="ice":
        seq=command["sequence"]
        if type(seq) is not int or not 1<=seq<=64:
            raise LiveWireError("ice_sequence")
        if command["candidate"] is not None:
            candidate(command["candidate"])
    return command
