"""Same-user IPC; network peers cannot write this file. No raw tokens in phone status."""
import hashlib
import json
import os
import stat
import tempfile
import time
from pathlib import Path
from . import shared_contract as w, shared_projection as projection
from .neonpack import strict_json

NAME="shared-observation-v1.json"
MAX_BYTES=32768
TTL=6

def private_root(root):
    root=Path(root)
    st=root.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077: raise ValueError("shared private runtime")
    return root

def publish(root,scope,status,now=None,*,sampled_monotonic=None):
    root=private_root(root)
    if not isinstance(scope,dict) or set(scope)!={"worldId","worldEpoch"}: raise ValueError("shared scope")
    monotonic=time.monotonic()
    sampled=monotonic if sampled_monotonic is None else sampled_monotonic
    if not projection.number(sampled,0,monotonic): raise ValueError("shared IPC monotonic sample")
    value={"version":1,"scope":scope,"publishedAt":time.time() if now is None else now,
           "sampledMonotonic":sampled,"status":status}
    raw=json.dumps(value,separators=(",",":"),allow_nan=False).encode()
    if len(raw)>MAX_BYTES: raise ValueError("shared IPC budget")
    fd,tmp=tempfile.mkstemp(prefix=".shared-",dir=root)
    try:
        with os.fdopen(fd,"wb") as f: f.write(raw)
        os.replace(tmp,root/NAME)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def remove(root):
    try: (private_root(root)/NAME).unlink(missing_ok=True)
    except (OSError,ValueError): pass

def load(root,scope,now=None,*,monotonic_now=None):
    now=time.time() if now is None else now
    monotonic_now=time.monotonic() if monotonic_now is None else monotonic_now
    root=private_root(root)
    fd=os.open(root/NAME,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size>MAX_BYTES: raise ValueError("shared IPC file")
        raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise ValueError("shared IPC budget")
    value=strict_json(raw)
    fields={"version","scope","publishedAt","status"}
    if not isinstance(value,dict) or set(value) not in (fields,fields|{"sampledMonotonic"}) or type(value["version"]) is not int or value["version"]!=1 or value["scope"]!=scope or not projection.number(value["publishedAt"],now-TTL,now):
        raise ValueError("shared IPC scope/freshness")
    status=value["status"]
    if not isinstance(status,dict): raise ValueError("shared IPC status")
    frames=status.get("projections",[])
    if not isinstance(frames,list) or len(frames)>w.MAX_PEERS: raise ValueError("shared IPC frames")
    # The mailbox itself lives six seconds, but a visitor may expire sooner.
    # Never let a phone refresh resurrect a layout after that visitor lease.
    age_ms=(now-value["publishedAt"])*1000
    sampled=value.get("sampledMonotonic")
    if "sampledMonotonic" in value:
        if not projection.number(sampled,max(0,monotonic_now-TTL),monotonic_now):
            raise ValueError("shared IPC monotonic freshness")
        age_ms=max(age_ms,(monotonic_now-sampled)*1000)
    elif "localMeshGeneration" in status:
        raise ValueError("shared mesh monotonic evidence required")
    fresh=[]
    for frame in frames:
        if not isinstance(frame,dict): raise ValueError("shared IPC frame")
        remaining=frame.get("remainingMs")
        if type(remaining) is int and 0<remaining<=5000 and age_ms<remaining:
            fresh.append(frame)
    if len(fresh)!=len(frames):
        status={**status,"projections":fresh}
        status.pop("displayLayout",None)
        status.pop("displaySeams",None)
        status.pop("displayTile",None)
    endpoints=status.get("authenticatedEndpoints",{})
    if not isinstance(endpoints,dict) or len(endpoints)>w.MAX_PEERS:
        raise ValueError("shared authenticated endpoint budget")
    filtered={}
    for identity,row in endpoints.items():
        if not w.hex64(identity) or not isinstance(row,dict) or set(row)!={"address","remainingMs"} or not isinstance(row["address"],str):
            raise ValueError("shared authenticated endpoint shape")
        remaining=row["remainingMs"]
        if type(remaining) is not int or not 0<remaining<=5000:
            raise ValueError("shared authenticated endpoint lease")
        if age_ms<remaining: filtered[identity]=row
    if "authenticatedEndpoints" in status:
        status={**status,"authenticatedEndpoints":filtered}
    if "authenticatedRosters" in status:
        rosters=status["authenticatedRosters"]
        if not isinstance(rosters,dict) or len(rosters)>w.MAX_PEERS or any(
                peer not in endpoints or not w.hex64(digest) for peer,digest in rosters.items()):
            raise ValueError("shared authenticated roster evidence")
        status={**status,"authenticatedRosters":{p:d for p,d in rosters.items() if p in filtered}}
    if "authenticatedTileRevisions" in status:
        tiles=status["authenticatedTileRevisions"]
        if not isinstance(tiles,dict) or len(tiles)>w.MAX_PEERS or any(
                peer not in endpoints or not w.hex64(digest) for peer,digest in tiles.items()):
            raise ValueError("shared authenticated tile evidence")
        status={**status,"authenticatedTileRevisions":{p:d for p,d in tiles.items() if p in filtered}}
    if "localMeshGeneration" in status and not w.hex64(status["localMeshGeneration"]):
        raise ValueError("shared local mesh generation")
    if "authenticatedMeshGenerations" in status:
        meshes=status["authenticatedMeshGenerations"]
        if not isinstance(meshes,dict) or len(meshes)>w.MAX_PEERS or any(
                p not in endpoints or not w.hex64(d) for p,d in meshes.items()):
            raise ValueError("shared authenticated mesh evidence")
        status={**status,"authenticatedMeshGenerations":{p:d for p,d in meshes.items() if p in filtered}}
    if "localDurableRound" in status:
        w.validate_term_report(status["localDurableRound"])
    if "authenticatedTopologyRounds" in status:
        rounds=status["authenticatedTopologyRounds"]
        if not isinstance(rounds,dict) or len(rounds)>w.MAX_PEERS:
            raise ValueError("shared topology round budget")
        fresh_rounds={}
        for peer,row in rounds.items():
            if (peer not in endpoints or not isinstance(row,dict)
                    or set(row)!={"epoch","revision","digest","term","voteDigest","membershipEpoch","remainingMs"}
                    or type(row["remainingMs"]) is not int
                    or not 0<row["remainingMs"]<=endpoints[peer]["remainingMs"]):
                raise ValueError("shared topology round lease")
            w.validate_term_report({k:v for k,v in row.items() if k!="remainingMs"})
            if peer in filtered and age_ms<row["remainingMs"]: fresh_rounds[peer]=row
        status={**status,"authenticatedTopologyRounds":fresh_rounds}
    if "authenticatedTopologyViews" in status:
        views=status["authenticatedTopologyViews"]
        if not isinstance(views,dict) or len(views)>w.MAX_PEERS: raise ValueError("shared topology view budget")
        fresh_views={}
        for peer,row in views.items():
            if (peer not in endpoints or not isinstance(row,dict) or set(row)!={"members","remainingMs"}
                    or not isinstance(row["members"],list) or not 1<=len(row["members"])<=w.MAX_PEERS+1
                    or not all(w.hex64(p) for p in row["members"]) or row["members"]!=sorted(set(row["members"]))
                    or peer not in row["members"] or type(row["remainingMs"]) is not int
                    or not 0<row["remainingMs"]<=endpoints[peer]["remainingMs"]):
                raise ValueError("shared authenticated topology view")
            if peer in filtered and age_ms<row["remainingMs"]: fresh_views[peer]=row
        status={**status,"authenticatedTopologyViews":fresh_views}
    if "displayTile" in status and len(filtered)!=len(endpoints):
        status.pop("displayTile",None)
    return status


def authenticated_addresses(root,scope,revision,network,now=None,*,roster=None):
    """Return current local TLS-derived addresses, never public status data."""
    from .shared_peer import private_endpoint
    status=load(root,scope,now)
    if status.get("controlRevision")!=revision or status.get("ecologyWrites") is not False:
        raise ValueError("shared authenticated address activation")
    if roster is not None and not w.hex64(roster): raise ValueError("shared expected roster")
    evidence=status.get("authenticatedRosters",{})
    return {identity:private_endpoint(row["address"],network)
            for identity,row in status.get("authenticatedEndpoints",{}).items()
            if roster is None or evidence.get(identity)==roster}

def _active_group_evidence(root,scope,revision,network,owner,approved,now=None,*,mesh=None):
    """Require matching live component views before *new* managed debits.

    Mesh writes require a strict majority of the fixed approved roster and
    matching durable term evidence. Legacy non-mesh components retain their
    previous policy. This is not a global consensus log or an ownership journal.
    """
    from .shared_peer import private_endpoint
    approved=set(approved)
    if owner in approved: raise ValueError("shared group owner in peer set")
    roster=w.roster_digest({owner,*approved})
    status=load(root,scope,now)
    if status.get("controlRevision")!=revision or status.get("ecologyWrites") is not False:
        raise ValueError("shared group activation")
    endpoints=status.get("authenticatedEndpoints",{})
    rosters=status.get("authenticatedRosters",{})
    views=status.get("authenticatedTopologyViews",{})
    peers=set(endpoints)
    if not peers or not peers<=approved or set(rosters)!=peers or set(views)!=peers:
        return {},status
    if mesh is not None:
        if mesh!=w.mesh_digest(roster) or status.get("localMeshGeneration")!=mesh:
            return {},status
        generations=status.get("authenticatedMeshGenerations",{})
        if set(generations)!=peers or any(d!=mesh for d in generations.values()): return {},status
    members=sorted({owner,*peers})
    if any(rosters[p]!=roster or views[p]["members"]!=members for p in peers):
        return {},status
    if mesh is not None:
        if not w.has_quorum({owner,*approved},members): return {},status
        reports=status.get("authenticatedTopologyRounds",{})
        if set(reports)!=peers: return {},status
        generations={owner:{"epoch":status.get("epoch"),"revision":status.get("revision")}}
        generations.update({p:{"epoch":r["epoch"],"revision":r["revision"]} for p,r in reports.items()})
        local=status.get("localDurableRound")
        epoch=local.get("membershipEpoch") if isinstance(local,dict) else None
        if not w.hex64(epoch) or any(r.get("membershipEpoch")!=epoch for r in reports.values()): return {},status
        try: agreed_round=w.topology_round(roster,mesh,generations,membership_epoch=epoch)
        except ValueError: return {},status
        if (not isinstance(local,dict) or local.get("digest")!=agreed_round["digest"]
                or any(local.get(k)!=v for k,v in generations[owner].items())): return {},status
        term=local["term"]
        if term<1 or any(r["digest"]!=agreed_round["digest"] or r["term"]!=term for r in reports.values()):
            return {},status
        status={**status,"agreedTopologyRound":{**agreed_round,"term":term,"membershipEpoch":epoch}}
    return {p:private_endpoint(endpoints[p]["address"],network) for p in peers},status


def active_group_addresses(root,scope,revision,network,owner,approved,now=None,*,mesh=None):
    addresses,_=_active_group_evidence(root,scope,revision,network,owner,approved,now,mesh=mesh)
    return addresses


def active_neighbor_authority(root,scope,revision,network,owner,approved,target,now=None,*,mesh=None,retained=None,require_retained=False):
    """Private local fence for a new debit, not a distributed consensus epoch.

    The observation session manager changes revision on admission/removal
    and epoch on restart. Bind both plus the agreed component and addresses
    so a refreshed heartbeat alone does not invalidate a prepared debit.
    No token, peer identity or endpoint is added to the phone summary.
    """
    addresses,status=_active_group_evidence(root,scope,revision,network,owner,approved,now,mesh=mesh)
    if target not in addresses: return None
    if mesh is not None and require_retained:
        agreed=status.get("agreedTopologyRound")
        generations={owner:{"epoch":status.get("epoch"),"revision":status.get("revision")}}
        generations.update({p:{"epoch":r["epoch"],"revision":r["revision"]}
                            for p,r in status["authenticatedTopologyRounds"].items()})
        if (retained is None or agreed is None
                or retained["mesh"]!=mesh or retained["generations"]!=generations
                or any(retained[k]!=v for k,v in agreed.items())):
            return None
    members=sorted({owner,*addresses})
    if abs(members.index(owner)-members.index(target))!=1: return None
    epoch=status.get("epoch")
    session_revision=status.get("revision")
    if not w.hex64(epoch) or type(session_revision) is not int or not 0<=session_revision<2**53:
        raise ValueError("shared topology session generation")
    body={"domain":"NeonOcean-local-debit-topology-v1","scope":scope,
          "controlRevision":revision,"sessionEpoch":epoch,"sessionRevision":session_revision,
          "owner":owner,"target":target,"roster":w.roster_digest({owner,*approved}),
          "mesh":mesh,"addresses":addresses,"componentRound":status.get("agreedTopologyRound") if mesh is not None else None}
    return hashlib.sha256(json.dumps(body,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()



def active_neighbor_addresses(root,scope,revision,network,owner,approved,now=None,*,mesh=None):
    """Select at most two facing logical seams from an agreed live component.
    All pair lanes may service historical receipts, but new movement must
    follow this ordered adjacency.
    """
    addresses=active_group_addresses(root,scope,revision,network,owner,approved,now,mesh=mesh)
    members=sorted({owner,*addresses})
    index=members.index(owner)
    adjacent={members[i] for i in (index-1,index+1) if 0<=i<len(members)}
    return {p:addresses[p] for p in adjacent}


def summary(status):
    if not isinstance(status,dict) or status.get("ecologyWrites") is not False: raise ValueError("shared status")
    count=status.get("members")
    if type(count) is not int or not 0<=count<=w.MAX_PEERS: raise ValueError("shared member count")
    frames=status.get("projections",[])
    regions=status.get("topology",{}).get("regions",[])
    if not isinstance(frames,list) or len(frames)>count or not isinstance(regions,list) or len(regions)>w.MAX_PEERS+1: raise ValueError("shared status size")
    rows=[];seen=set()
    for entry in frames:
        peer=entry["peer"];creatures=entry["rows"]
        region=next((r for r in regions if r["peer"]==peer),None)
        if not w.hex64(peer) or peer in seen or not isinstance(creatures,list) or len(creatures)>projection.PER_PEER or not region or not w.hex64(region["id"]) or type(region["compatible"]) is not bool:
            raise ValueError("shared status member")
        seen.add(peer)
        rows.append({"region":region["id"],"compatible":region["compatible"],"visitors":len(creatures)})
    total=sum(row["visitors"] for row in rows)
    if total>w.MAX_VISITORS: raise ValueError("shared status capacity")
    result={"available":True,"version":1,"state":"observation_only" if count else "independent",
            "members":count,"visitors":total,"visitorLimit":w.MAX_VISITORS,"regions":rows,
            "ecologyWrites":False}
    if "closure46" in status:
        from .shared_closure46 import status_summary as closure_summary
        try:
            result["closure46"]=closure_summary(status["closure46"])
        except (ValueError,TypeError,KeyError,AttributeError):
            # A malformed or stale closure report must not make the ordinary
            # observation summary claim a stronger state.
            result["closure46"]={"version":1,"phase":"independent","members":count,
                                  "live":0,"partitioned":False,"rejoined":False,
                                  "coordinatorAuthority":False,"ecologyWrites":False}
    if "localRoster" in status:
        local=status["localRoster"]
        endpoints=status.get("authenticatedEndpoints",{})
        evidence=status.get("authenticatedRosters",{})
        if (not isinstance(local,dict) or set(local)!={"digest","approved"} or not w.hex64(local["digest"])
                or type(local["approved"]) is not int or not 1<=local["approved"]<=w.MAX_PEERS
                or not isinstance(endpoints,dict) or not isinstance(evidence,dict)
                or len(endpoints)>min(count,local["approved"])
                or any(p not in endpoints or not w.hex64(d) for p,d in evidence.items())):
            raise ValueError("shared roster summary evidence")
        matching=sum(d==local["digest"] for d in evidence.values())
        result["rosterStatus"]={"approved":local["approved"],"compatibleOnline":len(endpoints),
            "matching":matching,"different":len(evidence)-matching,"legacy":len(endpoints)-len(evidence)}
    if "displayLayout" in status:
        from .shared_display import redacted_preview
        try:
            layout=redacted_preview(status["displayLayout"])
            peers={r["peer"] for r in status["displayLayout"]["screens"]}
            if len(layout["screens"])==len(rows)+1 and peers=={r["peer"] for r in regions} and len(peers)<=count+1 and all(r["compatible"] for r in rows):
                if "displaySeams" in status:
                    from .shared_display import redacted_seams
                    try: layout["seams"]=redacted_seams(status["displaySeams"],status["displayLayout"])
                    except (ValueError,TypeError,KeyError,AttributeError): pass
                result["displayLayout"]=layout
                from .shared_display import tile_agreement
                marker=status.get("displayTile")
                revision=status["displayLayout"]["revision"]
                result["displayTileAgreement"]=bool(
                    isinstance(marker,dict) and set(marker)=={"version","revision","ecologyWrites","remainingMs"}
                    and type(marker["version"]) is int and marker["version"]==1
                    and marker["revision"]==revision and marker["ecologyWrites"] is False
                    and type(marker["remainingMs"]) is int and 1<=marker["remainingMs"]<=5000
                    and tile_agreement(status["displayLayout"],status,status.get("localRoster",{}).get("digest"),revision))
        except (ValueError,TypeError,KeyError,AttributeError): pass
    if "eventFeed" in status:
        from .shared_events import validate
        try: result["eventFeed"]=validate(status["eventFeed"])
        except (ValueError,TypeError,KeyError,AttributeError): pass
    return result

def rendered_tile(root,scope,status,now):
    """Fresh frame-post-draw evidence, not merely calibration agreement."""
    from .shared_projection import number
    fd=os.open(private_root(root)/"health.json",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_size>65536:
            return False
        raw=f.read(65537)
    if len(raw)>65536: return False
    health=strict_json(raw)
    if not isinstance(health,dict) or health.get("worldScope")!=scope or health.get("frameWorldScope")!=scope or not number(health.get("timestamp"),now-6,now):
        return False
    display=health.get("displayV1")
    if not isinstance(display,dict) or display.get("headless") is not False or display.get("renderSuspended") is not False:
        return False
    tile=display.get("sharedTile")
    if not isinstance(tile,dict) or set(tile)!={"revision","managerEpoch","controlRevision","scope","presentedAt"}:
        return False
    return (tile["scope"]==scope and tile["revision"]==status["displayLayout"]["revision"]
            and tile["managerEpoch"]==status.get("epoch") and tile["controlRevision"]==status.get("controlRevision")
            and number(tile["presentedAt"],now-3,now))


def query(root,scope,now=None,*,control_revision=None):
    try:
        status=load(root,scope,now)
        if control_revision is not None and (type(status.get("controlRevision")) is not int or status["controlRevision"]!=control_revision):
            raise ValueError("shared IPC control revision changed")
        result=summary(status)
        if result.get("displayTileAgreement") is not None:
            result["displayTilePresented"]=False
            if result["displayTileAgreement"]:
                try: result["displayTilePresented"]=rendered_tile(root,scope,status,time.time() if now is None else now)
                except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError): pass
        return result
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError):
        return {"available":False,"version":1,"ecologyWrites":False}
