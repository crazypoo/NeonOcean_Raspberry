"""Authenticated-link observation projection, never an ecological resident."""
import math
import time
from . import shared_contract as w, shared_topology as topo
from .capacity_contract import RELEASE_RESIDENTS, PROXY_STOCKS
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
                     "capacity":RELEASE_RESIDENTS,"rows":sample(data)},owner,PER_PEER)

def validate(frame,owner,limit):
    if not isinstance(frame,dict) or set(frame)!={"owner","activation","revision","capacity","rows"} or frame["owner"]!=owner or not w.hex64(owner) or not w.hex64(frame["activation"]):
        raise ValueError("shared projection identity")
    if type(frame["revision"]) is not int or not 0<frame["revision"]<2**53 or type(frame["capacity"]) is not int or not 1<=frame["capacity"]<=1000:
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

def accept(row,frame,owner,now):
    if w.PROJECTION_CAP not in row["agreed"]["capabilities"]: raise ValueError("shared projection not negotiated")
    fresh=validate(frame,owner,row["agreed"]["maxVisitors"])
    old=row.get("projection")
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
