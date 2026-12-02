"""Observation topology only. Never grants ecological authority or migration."""
import hashlib
import math
import json
from . import shared_contract as w, shared_session as session

MAX_REGIONS=w.MAX_PEERS+1
WIDTH=1280
HEIGHT=720

def region_id(peer,activation):
    if not w.hex64(peer) or not w.hex64(activation): raise ValueError("shared region identity")
    return hashlib.sha256(("NeonOcean-Region-v1:"+peer+":"+activation).encode()).hexdigest()

def member(row):
    if not isinstance(row,dict) or set(row)!={"peer","activation","descriptor","capacity"} or not w.hex64(row["peer"]) or not w.hex64(row["activation"]): raise ValueError("shared member")
    if type(row["capacity"]) is not int or not 1<=row["capacity"]<=1000: raise ValueError("shared capacity")
    return {"peer":row["peer"],"activation":row["activation"],"descriptor":session.descriptor(row["descriptor"]),"capacity":row["capacity"]}

def topology(rows,local_peer):
    if not isinstance(rows,list) or not 1<=len(rows)<=MAX_REGIONS or not w.hex64(local_peer): raise ValueError("shared topology size")
    members=sorted((member(row) for row in rows),key=lambda row:row["peer"])
    peers=[r["peer"] for r in members]
    if len(set(peers))!=len(peers) or local_peer not in peers: raise ValueError("shared duplicate or missing local region")
    local=next(r for r in members if r["peer"]==local_peer)
    if any(r["descriptor"]["ocean"]!=local["descriptor"]["ocean"] for r in members): raise ValueError("shared different ocean")
    regions=[]
    for i,row in enumerate(members):
        compatible=row["descriptor"]==local["descriptor"]
        regions.append({"id":region_id(row["peer"],row["activation"]),"peer":row["peer"],
            "origin":[i*WIDTH,0],"size":[WIDTH,HEIGHT],"capacity":row["capacity"],
            "compatible":compatible,"poolOwner":row["peer"]})
    edges=[]
    for a,b in zip(regions,regions[1:]):
        edges.append({"left":a["id"],"right":b["id"],"boundary":b["origin"][0],
                      "migrationAllowed":False})
    canonical=json.dumps(members,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    return {"revision":hashlib.sha256(canonical).hexdigest(),"coordinatorCandidate":peers[0],
            "regions":regions,"edges":edges,"declaredCapacity":sum(r["capacity"] for r in regions),
            "ecologyWrites":False}

def position(region,x,y):
    if not isinstance(region,dict) or not isinstance(region.get("origin"),list) or region.get("size")!=[WIDTH,HEIGHT]: raise ValueError("shared region")
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in (x,y)) or not 0<=x<=WIDTH or not 0<=y<=HEIGHT:
        raise ValueError("shared local position")
    return [region["origin"][0]+x,region["origin"][1]+y]

def visible(regions,viewport,limit=MAX_REGIONS):
    if not isinstance(viewport,(list,tuple)) or len(viewport)!=4 or any(type(x) not in (int,float) or not math.isfinite(x) for x in viewport): raise ValueError("shared viewport")
    x,y,width,height=viewport
    if width<=0 or height<=0 or width>WIDTH*MAX_REGIONS or height>HEIGHT or type(limit) is not int or not 1<=limit<=MAX_REGIONS or len(regions)>MAX_REGIONS: raise ValueError("shared viewport bounds")
    return [r["id"] for r in regions if r["origin"][0]<x+width and r["origin"][0]+WIDTH>x and r["origin"][1]<y+height and r["origin"][1]+HEIGHT>y][:limit]
