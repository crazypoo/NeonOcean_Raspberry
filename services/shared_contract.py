"""SHARED V1 contract. No listener, discovery publisher or ecology authority.
A verified signature proves key possession, not trust or permission.
"""
import hashlib
import re
import secrets
import time

SERVICE="_neonshare._tcp"
VERSION=1
MAX_PEERS=4
MAX_VISITORS=32
MAX_FRAME_BYTES=16384
LEASE_SECONDS=15
CAPABILITIES=("observe_v1",)
PROJECTION_CAP="projection_v1"
SUPPORTED=CAPABILITIES+(PROJECTION_CAP,)
DELTA_CAP="projection_delta_v1"
EXTENDED=tuple(sorted(SUPPORTED+(DELTA_CAP,)))
ROSTER_CAP="topology_roster_v1"
ROSTER_EXTENDED=tuple(sorted(EXTENDED+(ROSTER_CAP,)))
TILE_CAP="display_tile_v1"
TILE_EXTENDED=tuple(sorted(ROSTER_EXTENDED+(TILE_CAP,)))
VIEW_CAP="topology_view_v1"
VIEW_EXTENDED=tuple(sorted(ROSTER_EXTENDED+(VIEW_CAP,)))
FULL_EXTENDED=tuple(sorted(TILE_EXTENDED+(VIEW_CAP,)))
MESH_CAP="topology_mesh_v4"
MESH_EXTENDED=tuple(sorted(VIEW_EXTENDED+(MESH_CAP,)))
MESH_FULL=tuple(sorted(FULL_EXTENDED+(MESH_CAP,)))
ROUND_CAP="topology_round_v1"
ROUND_EXTENDED=tuple(sorted(MESH_EXTENDED+(ROUND_CAP,)))
ROUND_FULL=tuple(sorted(MESH_FULL+(ROUND_CAP,)))
DURABLE_ROUND_CAP="topology_round_v2"
DURABLE_ROUND_EXTENDED=tuple(sorted(MESH_EXTENDED+(DURABLE_ROUND_CAP,)))
DURABLE_ROUND_FULL=tuple(sorted(MESH_FULL+(DURABLE_ROUND_CAP,)))
TERM_CAP="topology_round_v3"
TERM_EXTENDED=tuple(sorted(MESH_EXTENDED+(TERM_CAP,)))
TERM_FULL=tuple(sorted(MESH_FULL+(TERM_CAP,)))
LEASE_ROUND_CAP="topology_round_v4"
LEASE_ROUND_EXTENDED=tuple(sorted(MESH_EXTENDED+(LEASE_ROUND_CAP,)))
LEASE_ROUND_FULL=tuple(sorted(MESH_FULL+(LEASE_ROUND_CAP,)))
MEMBERSHIP_CAP="topology_round_v5"
MEMBERSHIP_EXTENDED=tuple(sorted(MESH_EXTENDED+(MEMBERSHIP_CAP,)))
MEMBERSHIP_FULL=tuple(sorted(MESH_FULL+(MEMBERSHIP_CAP,)))
EPOCH_CAP="topology_round_v6"
EPOCH_EXTENDED=tuple(sorted(MESH_EXTENDED+(EPOCH_CAP,)))
EPOCH_FULL=tuple(sorted(MESH_FULL+(EPOCH_CAP,)))
ACTIVATION_CAP="topology_round_v7"
ACTIVATION_EXTENDED=tuple(sorted(MESH_EXTENDED+(ACTIVATION_CAP,)))
ACTIVATION_FULL=tuple(sorted(MESH_FULL+(ACTIVATION_CAP,)))
ROUND_CHALLENGE_SECONDS=8
HEX64=re.compile(r"[0-9a-f]{64}\Z")

def hex64(value):
    return isinstance(value,str) and HEX64.fullmatch(value) is not None

def identity(public_key):
    if not isinstance(public_key,bytes) or len(public_key)!=32:
        raise ValueError("Ed25519 public key")
    return hashlib.sha256(public_key).hexdigest()

def discovery():
    # No owner name, world ID, location, resident count, token or control URL.
    return {"v":"1","role":"guest_observe"}

def validate_discovery(value):
    if not isinstance(value,dict) or value!=discovery():
        raise ValueError("shared discovery")
    return True

def challenge():
    return secrets.token_hex(32)

def roster_digest(identities):
    rows=sorted(identities)
    if not 2<=len(rows)<=MAX_PEERS+1 or len(set(rows))!=len(rows) or not all(hex64(x) for x in rows):
        raise ValueError("shared topology roster")
    return hashlib.sha256(("NeonOcean-topology-roster-v1\n"+"\n".join(rows)).encode("ascii")).hexdigest()

def mesh_digest(roster,base_port=5100):
    if not hex64(roster) or type(base_port) is not int or not 1024<=base_port<=65496:
        raise ValueError("shared mesh generation")
    return hashlib.sha256(("NeonOcean-mesh-v4\n"+roster+"\n"+str(base_port)).encode("ascii")).hexdigest()

def topology_round(roster,mesh,generations,*,membership_epoch=None):
    """Canonical component round. The lowest identity coordinates the round,
    but the digest itself grants no ownership or exclusive write authority."""
    if not hex64(roster) or mesh!=mesh_digest(roster):
        raise ValueError("shared round configuration")
    if not isinstance(generations,dict) or not 2<=len(generations)<=MAX_PEERS+1:
        raise ValueError("shared round members")
    rows=[]
    for identity in generations:
        if not hex64(identity): raise ValueError("shared round member")
    for identity in sorted(generations):
        row=generations[identity]
        if not isinstance(row,dict) or set(row)!={"epoch","revision"} or not hex64(row["epoch"]) or type(row["revision"]) is not int or not 0<=row["revision"]<2**53:
            raise ValueError("shared round generation")
        rows.append(identity+":"+row["epoch"]+":"+str(row["revision"]))
    digest=hashlib.sha256(("NeonOcean-topology-round-v1\n"+roster+"\n"+mesh+"\n"+"\n".join(rows)).encode("ascii")).hexdigest()
    if membership_epoch is not None:
        if not hex64(membership_epoch): raise ValueError("shared membership epoch")
        digest=hashlib.sha256(("NeonOcean-topology-membership-round-v1\n"+membership_epoch+"\n"+digest).encode("ascii")).hexdigest()
    return {"coordinator":min(generations),"digest":digest}


def validate_round_report(value):
    if (not isinstance(value,dict) or set(value)!={"epoch","revision","digest"}
            or not hex64(value["epoch"]) or type(value["revision"]) is not int
            or not 0<=value["revision"]<2**53
            or (value["digest"] is not None and not hex64(value["digest"]))):
        raise ValueError("shared round report")
    return dict(value)


def has_quorum(approved,members):
    """Strict majority of the fixed approved roster, including self."""
    approved=set(approved);members=set(members)
    roster_digest(approved)
    return members<=approved and len(members)>len(approved)//2


def validate_term_report(value):
    fields={"epoch","revision","digest","term","voteDigest"}
    if not isinstance(value,dict) or set(value) not in (fields,fields|{"membershipEpoch"}):
        raise ValueError("shared term report")
    validate_round_report({k:value[k] for k in ("epoch","revision","digest")})
    term=value["term"];vote=value["voteDigest"];active=value["digest"]
    if (type(term) is not int or not 0<=term<2**53
            or (term==0 and vote is not None)
            or (term>0 and not hex64(vote))
            or (active is not None and (term==0 or active!=vote))):
        raise ValueError("shared term vote")
    if "membershipEpoch" in value and (value["membershipEpoch"] is not None and not hex64(value["membershipEpoch"]) or active is not None and value["membershipEpoch"] is None):
        raise ValueError("shared term membership epoch")
    return dict(value)


def round_exchange(report,echo,now=None):
    if echo is not None and not hex64(echo): raise ValueError("shared round echo")
    token=challenge()
    return {"report":validate_term_report(report),"challenge":token,"echo":echo},(token,time.monotonic() if now is None else now)


def read_round_exchange(packet,expected,now=None):
    """Anchor incoming authority to a challenge issued on this TLS stream.
    A first unsolicited heartbeat can bootstrap term metadata, not authority.
    """
    now=time.monotonic() if now is None else now
    if (not isinstance(packet,dict) or set(packet)!={"report","challenge","echo"}
            or not hex64(packet["challenge"])):
        raise ValueError("shared round exchange")
    report=validate_term_report(packet["report"])
    if expected is None:
        if packet["echo"] is not None: raise ValueError("shared unexpected round echo")
        report={**report,"digest":None}
        deadline=now+5
    else:
        token,issued=expected
        if packet["echo"]!=token or not 0<=now-issued<ROUND_CHALLENGE_SECONDS:
            raise ValueError("shared stale round challenge")
        deadline=min(now+5,issued+ROUND_CHALLENGE_SECONDS)
    return report,packet["challenge"],deadline


def agreed_capabilities(caps):
    return caps in (list(CAPABILITIES),list(SUPPORTED),list(EXTENDED),list(ROSTER_EXTENDED),list(TILE_EXTENDED),list(VIEW_EXTENDED),list(FULL_EXTENDED),list(MESH_EXTENDED),list(MESH_FULL),list(ROUND_EXTENDED),list(ROUND_FULL),list(DURABLE_ROUND_EXTENDED),list(DURABLE_ROUND_FULL),list(TERM_EXTENDED),list(TERM_FULL),list(LEASE_ROUND_EXTENDED),list(LEASE_ROUND_FULL),list(MEMBERSHIP_EXTENDED),list(MEMBERSHIP_FULL),list(EPOCH_EXTENDED),list(EPOCH_FULL),list(ACTIVATION_EXTENDED),list(ACTIVATION_FULL))

def offer(projection=False,delta=False,roster=False,tile=False,view=False,mesh=False,rounds=False,durable_rounds=False,terms=False,leased_rounds=False,membership=False,epochs=False,activation=False):
    caps=ROSTER_EXTENDED if projection and delta and roster else EXTENDED if projection and delta else SUPPORTED if projection else CAPABILITIES
    if ROSTER_CAP in caps: caps=tuple(sorted(caps+((TILE_CAP,) if tile else ())+((VIEW_CAP,) if view else ())))
    if mesh and VIEW_CAP in caps: caps=tuple(sorted(caps+(MESH_CAP,)))
    if MESH_CAP in caps:
        if activation: caps=tuple(sorted(caps+(ACTIVATION_CAP,)))
        elif epochs: caps=tuple(sorted(caps+(EPOCH_CAP,)))
        elif membership: caps=tuple(sorted(caps+(MEMBERSHIP_CAP,)))
        elif leased_rounds: caps=tuple(sorted(caps+(LEASE_ROUND_CAP,)))
        elif terms: caps=tuple(sorted(caps+(TERM_CAP,)))
        elif durable_rounds: caps=tuple(sorted(caps+(DURABLE_ROUND_CAP,)))
        elif rounds: caps=tuple(sorted(caps+(ROUND_CAP,)))
    return {"version":VERSION,"capabilities":list(caps),"maxVisitors":MAX_VISITORS,"maxFrameBytes":MAX_FRAME_BYTES,"leaseSeconds":LEASE_SECONDS}

def validate_offer(value):
    if not isinstance(value,dict) or set(value)!=set(offer()) or type(value["version"]) is not int or value["version"]!=VERSION:
        raise ValueError("shared version")
    caps=value["capabilities"]
    if not isinstance(caps,list) or len(caps)>8 or any(not isinstance(c,str) or len(c)>32 or not re.fullmatch(r"[a-z0-9_]+",c) for c in caps) or len(set(caps))!=len(caps):
        raise ValueError("shared capabilities")
    for name,maximum in (("maxVisitors",MAX_VISITORS),("maxFrameBytes",MAX_FRAME_BYTES),("leaseSeconds",LEASE_SECONDS)):
        if type(value[name]) is not int or not 1<=value[name]<=maximum:
            raise ValueError("shared limit")
    if value["maxFrameBytes"]<256:
        raise ValueError("shared frame limit")
    return value

def negotiate(local,remote):
    a,b=validate_offer(local),validate_offer(remote)
    caps=sorted(set(a["capabilities"])&set(b["capabilities"])&(set(ROUND_FULL)|set(DURABLE_ROUND_FULL)|set(TERM_FULL)|set(LEASE_ROUND_FULL)|set(MEMBERSHIP_FULL)|set(EPOCH_FULL)|set(ACTIVATION_FULL)))
    if "observe_v1" not in caps: raise ValueError("no compatible shared capability")
    if min(a["maxFrameBytes"],b["maxFrameBytes"])<4096 and PROJECTION_CAP in caps: caps.remove(PROJECTION_CAP)
    if PROJECTION_CAP not in caps and DELTA_CAP in caps: caps.remove(DELTA_CAP)
    if DELTA_CAP not in caps and ROSTER_CAP in caps: caps.remove(ROSTER_CAP)
    if ROSTER_CAP not in caps:
        for optional in (TILE_CAP,VIEW_CAP):
            if optional in caps: caps.remove(optional)
    if VIEW_CAP not in caps and MESH_CAP in caps: caps.remove(MESH_CAP)
    if MESH_CAP not in caps:
        for optional in (ROUND_CAP,DURABLE_ROUND_CAP,TERM_CAP,LEASE_ROUND_CAP,MEMBERSHIP_CAP,EPOCH_CAP,ACTIVATION_CAP):
            if optional in caps: caps.remove(optional)
    if ACTIVATION_CAP in caps:
        for optional in (ROUND_CAP,DURABLE_ROUND_CAP,TERM_CAP,LEASE_ROUND_CAP,MEMBERSHIP_CAP,EPOCH_CAP):
            if optional in caps: caps.remove(optional)
    elif EPOCH_CAP in caps:
        for optional in (ROUND_CAP,DURABLE_ROUND_CAP,TERM_CAP,LEASE_ROUND_CAP,MEMBERSHIP_CAP):
            if optional in caps: caps.remove(optional)
    elif MEMBERSHIP_CAP in caps:
        for optional in (ROUND_CAP,DURABLE_ROUND_CAP,TERM_CAP,LEASE_ROUND_CAP):
            if optional in caps: caps.remove(optional)
    elif LEASE_ROUND_CAP in caps:
        for optional in (ROUND_CAP,DURABLE_ROUND_CAP,TERM_CAP):
            if optional in caps: caps.remove(optional)
    elif TERM_CAP in caps:
        for optional in (ROUND_CAP,DURABLE_ROUND_CAP):
            if optional in caps: caps.remove(optional)
    elif ROUND_CAP in caps and DURABLE_ROUND_CAP in caps: caps.remove(ROUND_CAP)
    return {"version":VERSION,"capabilities":caps,**{k:min(a[k],b[k]) for k in ("maxVisitors","maxFrameBytes","leaseSeconds")}}

def transcript(initiator,responder,initiator_nonce,responder_nonce,signer,agreed):
    if not all(hex64(x) for x in (initiator,responder,initiator_nonce,responder_nonce,signer)) or initiator==responder or initiator_nonce==responder_nonce or signer not in (initiator,responder):
        raise ValueError("shared transcript identity")
    agreed=validate_offer(agreed)
    if not agreed_capabilities(agreed["capabilities"]):
        raise ValueError("shared transcript capabilities")
    # Fixed ASCII transcript, signed independently by each endpoint.
    fields=("NeonOcean-SHARED-V1",initiator,responder,initiator_nonce,responder_nonce,signer,"guest_observe",",".join(agreed["capabilities"]),str(agreed["maxVisitors"]),str(agreed["maxFrameBytes"]),str(agreed["leaseSeconds"]))
    return "\n".join(fields).encode("ascii")

class Admission:
    """Bounded process-local anti-replay and rate limit; caller owns one thread.
    Never evict live nonces to make room for new requests."""
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.window=None
        self.global_count=0
        self.peers={}
        self.pending={}
    def allow(self,peer):
        if not hex64(peer): return False
        now=self.clock()
        if self.window is None or now-self.window>=10:
            self.window=now;self.global_count=0;self.peers.clear()
        if self.global_count>=32 or self.peers.get(peer,0)>=4: return False
        self.global_count+=1;self.peers[peer]=self.peers.get(peer,0)+1
        return True
    def issue(self,peer):
        if not self.allow(peer): raise ValueError("shared rate limit")
        now=self.clock()
        self.pending={k:v for k,v in self.pending.items() if v[1]>now}
        if len(self.pending)>=16: raise ValueError("shared challenge capacity")
        nonce=challenge()
        self.pending[nonce]=(peer,now+10)
        return nonce
    def consume(self,peer,nonce):
        if not hex64(peer) or not hex64(nonce): return False
        value=self.pending.get(nonce)
        if value is None or value[0]!=peer or self.clock()>=value[1]: return False
        del self.pending[nonce]
        return True

def guest_allowed(enabled,peer,public_key,pins):
    # Same Wi-Fi and self-signed keys alone are never authorization.
    # Until trust provisioning exists, the runtime must remain closed.
    return enabled is True and hex64(peer) and isinstance(public_key,bytes) and len(public_key)==32 and identity(public_key)==peer and isinstance(pins,dict) and pins.get(peer)==public_key.hex()
