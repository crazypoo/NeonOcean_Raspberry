"""Authenticated-link observation projection, never an ecological resident."""
import math
import json
import time
from . import shared_contract as w, shared_topology as topo
from .capacity_contract import PROFILE_LIMITS, PROXY_STOCKS, runtime_limit, world_limit
from .scale_roster import UUID, ID

PER_PEER=8
MIN_FRAME_BYTES=4096

def number(v,lo,hi):
    return type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi

def sample(data):
    rows=[]
    for c in data["world"]["creatures"]:
        uid,species=c["uuid"],c["spec"]["id"]
        if species in PROXY_STOCKS: continue
        pos=c["pos"]["$vec2"]
        # The authoritative simulation can include out-of-view positions;
        # omit those rather than invent a coordinate or clamp a living subject.
        if len(pos)!=2 or not number(pos[0],0,topo.WIDTH) or not number(pos[1],0,topo.HEIGHT): continue
        rows.append({"uuid":uid,"species":species,"position":list(pos)})
    rows.sort(key=lambda v:v["uuid"])
    return rows[:PER_PEER]

def project(data,sid,activation,owner):
    return validate({"owner":owner,"activation":activation,"revision":sid,
                     "capacity":world_limit(data),"rows":sample(data)},owner,PER_PEER)

def validate(frame,owner,limit):
    if not isinstance(frame,dict) or set(frame)!={"owner","activation","revision","capacity","rows"} or frame["owner"]!=owner or not w.hex64(owner) or not w.hex64(frame["activation"]):
        raise ValueError("shared projection identity")
    if (type(frame["revision"]) is not int or not 0<frame["revision"]<2**53
            or type(frame["capacity"]) is not int or frame["capacity"] not in PROFILE_LIMITS.values()):
        raise ValueError("shared projection revision")
    rows=frame["rows"]
    if not isinstance(rows,list) or len(rows)>min(PER_PEER,limit,frame["capacity"]): raise ValueError("shared projection capacity")
    safe=[];seen=set()
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"uuid","species","position"}:
            raise ValueError("shared projection fields")
        uid,species,pos=row["uuid"],row["species"],row["position"]
        if not isinstance(uid,str) or not UUID.fullmatch(uid) or uid in seen or not isinstance(species,str) or not ID.fullmatch(species) or species in PROXY_STOCKS or not isinstance(pos,list) or len(pos)!=2 or not number(pos[0],0,topo.WIDTH) or not number(pos[1],0,topo.HEIGHT):
            raise ValueError("shared projection row")
        seen.add(uid);safe.append({"uuid":uid,"species":species,"position":list(pos)})
    return {**frame,"rows":safe}

def encode(frame,previous,agreed):
    """Per-link delta only against the last successfully sent full state."""
    if previous is None or w.DELTA_CAP not in agreed["capabilities"]:
        return frame
    if any(frame[k]!=previous[k] for k in ("owner","activation","capacity")) or frame["revision"]<previous["revision"]:
        return frame
    current={r["uuid"]:r for r in frame["rows"]}
    old={r["uuid"]:r for r in previous["rows"]}
    if list(current)!=sorted(current) or list(old)!=sorted(old):
        return frame
    removed=sorted(old.keys()-current.keys())
    changed=[current[k] for k in sorted(current) if current[k]!=old.get(k)]
    delta={k:frame[k] for k in ("owner","activation","capacity","revision")}
    delta.update(baseRevision=previous["revision"],removed=removed,upsert=changed)
    def size(value):
        return len(json.dumps(value,separators=(",",":"),allow_nan=False).encode())
    return delta if size(delta)<size(frame) else frame


def expand(frame,previous,owner,agreed):
    if not isinstance(frame,dict) or "baseRevision" not in frame:
        return validate(frame,owner,agreed["maxVisitors"])
    if w.DELTA_CAP not in agreed["capabilities"] or previous is None:
        raise ValueError("shared delta not negotiated or missing base")
    if set(frame)!={"owner","activation","capacity","revision","baseRevision","removed","upsert"}:
        raise ValueError("shared delta fields")
    if (type(frame["baseRevision"]) is not int or frame["baseRevision"]!=previous["revision"]
            or any(frame[k]!=previous[k] for k in ("owner","activation","capacity"))
            or type(frame["revision"]) is not int or frame["revision"]<previous["revision"]):
        raise ValueError("shared delta base mismatch")
    header={k:frame[k] for k in ("owner","activation","capacity","revision")}
    changed=validate({**header,"rows":frame["upsert"]},owner,agreed["maxVisitors"])["rows"]
    removed=frame["removed"]
    old={r["uuid"]:r for r in previous["rows"]}
    if (not isinstance(removed,list) or len(removed)>PER_PEER
            or any(not isinstance(v,str) or not UUID.fullmatch(v) or v not in old for v in removed)
            or removed!=sorted(set(removed))):
        raise ValueError("shared delta removals")
    ids=[r["uuid"] for r in changed]
    if ids!=sorted(ids) or any(k in removed for k in ids) or any(old.get(r["uuid"])==r for r in changed):
        raise ValueError("shared delta changes")
    if frame["revision"]==previous["revision"] and (removed or changed):
        raise ValueError("shared delta conflicting revision")
    for uid in removed: del old[uid]
    for r in changed: old[r["uuid"]]=r
    return validate({**header,"rows":[old[k] for k in sorted(old)]},owner,agreed["maxVisitors"])


def accept(row,frame,owner,now):
    if w.PROJECTION_CAP not in row["agreed"]["capabilities"]: raise ValueError("shared projection not negotiated")
    old=row.get("projection")
    fresh=expand(frame,old,owner,row["agreed"])
    if old is not None:
        if old["activation"]!=fresh["activation"] or fresh["revision"]<old["revision"] or (fresh["revision"]==old["revision"] and old!=fresh):
            raise ValueError("shared stale or conflicting projection")
    row["projection"]=fresh
    row["projectionDeadline"]=min(row["deadline"],now+5)
    return fresh

def export(sessions,local_frame,local_descriptor,now):
    sessions.expire()
    members=[{"peer":local_frame["owner"],"activation":local_frame["activation"],"capacity":local_frame["capacity"],"descriptor":local_descriptor}]
    visible=[]
    for peer,row in sorted(sessions.rows.items()):
        frame=row.get("projection")
        if not frame or now>=row.get("projectionDeadline",0): continue
        members.append({"peer":peer,"activation":frame["activation"],"capacity":frame["capacity"],"descriptor":row["descriptor"]})
        visible.append({"peer":peer,"session":row["session"],"revision":frame["revision"],"sequence":row["sequence"],
                        "remainingMs":max(0,int((row["projectionDeadline"]-now)*1000)),"rows":frame["rows"]})
    return {"topology":topo.topology(members,local_frame["owner"]),"projections":visible,
            "visitorCount":sum(len(v["rows"]) for v in visible),"ecologyWrites":False}
