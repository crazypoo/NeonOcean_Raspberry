"""World-scoped read of committed life summaries and retained event pages."""
import math
from .world_store import WorldStore
from .background_events import page,LIMIT
from .bootstrap import valid_request_id

def query(worlds,cmd):
    keys={"op","worldId","revision","offset","limit"}
    if set(cmd) not in (keys,keys|{"snapshotId"}) or cmd["op"]!="background_summary_v1": raise ValueError("background summary envelope")
    key,rev,offset,limit=(cmd[k] for k in ("worldId","revision","offset","limit"))
    if not isinstance(key,str) or (key!="legacy" and not valid_request_id(key)) or type(rev) is not int or not 0<=rev<2147483647 or type(offset) is not int or not 0<=offset<=LIMIT or type(limit) is not int or not 1<=limit<=20 or ("snapshotId" in cmd and (type(cmd["snapshotId"]) is not int or cmd["snapshotId"]<=0)) or (offset and "snapshotId" not in cmd):
        raise ValueError("background summary bounds")
    state=worlds.read()
    if state["revision"]!=rev or key not in state["worlds"] or worlds.transitioning():
        return {"available":False,"version":1,"error":"world_changed"}
    root=worlds.world_root(key)
    if not (root/"world.sqlite3").exists(): return {"available":False,"version":1,"error":"unavailable"}
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        snap=store.load()
        if not snap or snap["snapshotId"]!=snap["headSnapshotId"]: return {"available":False,"version":1,"error":"unavailable"}
        sid=snap["snapshotId"]
        if cmd.get("snapshotId",sid)!=sid: return {"available":False,"version":1,"error":"snapshot_changed"}
        data=snap["data"]
        life=data["life"]
        creatures=data["world"]["creatures"]
        def avg(field):
            vals=[c.get(field) for c in creatures]
            if not vals or any(type(v) not in (float,int) or not math.isfinite(v) or v<0 for v in vals): return None
            return sum(vals)/len(vals)
        events,total=page(store.db,key,sid,offset,limit)
        if offset>total: raise ValueError("background event offset")
        result={"available":True,"version":1,"worldId":key,"revision":rev,"snapshotId":sid,"savedAt":snap["savedAt"],"population":len(creatures),"lifeClock":life.get("clock"),"meanHealth":avg("health"),"meanAgeSeconds":avg("age_seconds"),"births":life.get("births"),"deaths":life.get("deaths"),"events":events,"totalEvents":total,"offset":offset,"nextOffset":offset+len(events) if offset+len(events)<total else None}
    finally: store.close()
    if worlds.read()["revision"]!=rev or worlds.transitioning():
        return {"available":False,"version":1,"error":"world_changed"}
    return result
