"""Bounded read-only roster pages. A snapshot change requires restart, never mixed pages."""
import re
from .capacity_contract import NATIVE_EXPLORATION_MAX
ID = re.compile(r"[a-z][a-z0-9_]{0,47}\Z")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
MAX_PAGE = 20

def validate(cmd):
    if not isinstance(cmd,dict) or cmd.get("op")!="scale_roster_v1":
        raise ValueError("roster command")
    required={"op","offset","limit"}
    if set(cmd) not in (required,required|{"snapshotId"},required|{"snapshotId","worldId","worldEpoch"}):
        raise ValueError("roster envelope")
    offset,limit=cmd["offset"],cmd["limit"]
    if type(offset) is not int or not 0<=offset<=NATIVE_EXPLORATION_MAX or type(limit) is not int or not 1<=limit<=MAX_PAGE:
        raise ValueError("roster range")
    if "snapshotId" in cmd:
        if type(cmd["snapshotId"]) is not int or not 0<cmd["snapshotId"]<2**63:
            raise ValueError("roster snapshot")
    elif offset:
        raise ValueError("roster continuation")
    if "worldId" in cmd and (not isinstance(cmd["worldId"],str) or not 1<=len(cmd["worldId"])<=48 or type(cmd["worldEpoch"]) is not int or not 0<=cmd["worldEpoch"]<=2147483646):
        raise ValueError("roster world")
    return offset,limit

def page(cmd,common,creatures,proxy_keys):
    offset,limit=validate(cmd)
    if "snapshotId" in cmd and (cmd["snapshotId"]!=common["snapshotId"] or cmd.get("worldId")!=common.get("worldId") or cmd.get("worldEpoch")!=common.get("worldEpoch")):
        return {"available":False,"version":1,"error":"snapshot_changed"}
    if len(creatures)>NATIVE_EXPLORATION_MAX:
        raise ValueError("roster capacity")
    rows=[];seen=set();proxies=0
    for creature in creatures:
        uid,sid=creature["uuid"],creature["spec"]["id"]
        if not UUID.fullmatch(uid) or not ID.fullmatch(sid) or uid in seen:
            raise ValueError("roster identity")
        seen.add(uid)
        proxy=sid in proxy_keys
        proxies+=int(proxy)
        rows.append({"uuid":uid,"species":sid,"kind":"proxy" if proxy else "individual"})
    rows.sort(key=lambda r:r["uuid"])
    total=len(rows)
    if offset>total:
        raise ValueError("roster offset")
    end=min(total,offset+limit)
    return dict(common,version=1,total=total,individualCount=total-proxies,proxyCount=proxies,
                offset=offset,items=rows[offset:end],nextOffset=end if end<total else None)


def observe_page(cmd,common,creatures,proxy_keys):
    """Observation-only full-population species index or filtered UUID page."""
    if cmd.get("op")!="observe_roster_v1" or cmd.get("kind") not in ("species","individuals"):
        raise ValueError("observe roster kind")
    kind=cmd["kind"]
    species=cmd.get("species")
    if ("species" in cmd and (kind!="individuals" or not isinstance(species,str) or not ID.fullmatch(species))):
        raise ValueError("observe species")
    base={k:v for k,v in cmd.items() if k not in ("kind","species")}
    base["op"]="scale_roster_v1"
    offset,limit=validate(base)
    if "snapshotId" in base and (base["snapshotId"]!=common["snapshotId"] or base.get("worldId")!=common.get("worldId") or base.get("worldEpoch")!=common.get("worldEpoch")):
        return {"available":False,"version":1,"error":"snapshot_changed"}
    # Validate the full roster before filtering, not only matching rows.
    page(dict(base,offset=0),common,creatures,proxy_keys)
    if kind=="individuals":
        chosen=creatures if species is None else [c for c in creatures if c["spec"]["id"]==species]
        return dict(page(base,common,chosen,proxy_keys),kind=kind,species=species)
    from collections import Counter
    counts=Counter(c["spec"]["id"] for c in creatures)
    rows=[{"species":sid,"count":count} for sid,count in sorted(counts.items())]
    if offset>len(rows): raise ValueError("observe species offset")
    end=min(offset+limit,len(rows))
    return dict(common,version=1,kind=kind,total=len(rows),population=len(creatures),offset=offset,items=rows[offset:end],nextOffset=end if end<len(rows) else None)
