"""Ephemeral sampled observation events. No ecological events or push delivery."""
import hashlib
import secrets
import time

MAX_EVENTS=8
KINDS={"members_changed","regions_changed","layout_changed"}

class Events:
    def __init__(self):
        self.reset()
    def reset(self):
        self.scope=None
        self.stream=secrets.token_hex(16)
        self.sequence=0
        self.previous=None
        self.rows=[]
    def sample(self,scope,status,now=None):
        now=time.time() if now is None else now
        if scope is None or status.get("available") is not True:
            self.reset()
            return None
        if scope!=self.scope:
            self.reset()
            self.scope=dict(scope)
        state=(status["members"],tuple(sorted(r["region"] for r in status["regions"])),
               status.get("displayLayout"))
        if self.previous is not None:
            old=self.previous
            for kind,before,after in (("members_changed",old[0],state[0]),
                    ("regions_changed",len(old[1]),len(state[1])),
                    ("layout_changed",int(old[2] is not None),int(state[2] is not None))):
                changed=before!=after
                if kind=="regions_changed": changed=old[1]!=state[1]
                if kind=="layout_changed": changed=old[2]!=state[2]
                if not changed: continue
                self.sequence+=1
                row={"sequence":self.sequence,"id":event_id(self.stream,self.sequence),
                     "kind":kind,"before":before,"after":after,"sampledAt":now}
                self.rows.append(row)
            self.rows=self.rows[-MAX_EVENTS:]
        self.previous=state
        return {"stream":self.stream,"events":[dict(row) for row in self.rows]}

def event_id(stream,sequence):
    return hashlib.sha256(("NeonOcean-Shared-Observation-v1:"+stream+":"+str(sequence)).encode("ascii")).hexdigest()

def validate(feed):
    import math
    import re
    if not isinstance(feed,dict) or set(feed)!={"stream","events"} or not isinstance(feed["stream"],str) or not re.fullmatch(r"[0-9a-f]{32}",feed["stream"]):
        raise ValueError("shared event stream")
    rows=feed["events"]
    if not isinstance(rows,list) or len(rows)>MAX_EVENTS: raise ValueError("shared event count")
    previous=None
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"sequence","id","kind","before","after","sampledAt"}:
            raise ValueError("shared event shape")
        seq=row["sequence"]
        if type(seq) is not int or not 1<=seq<2**53 or (previous is not None and seq!=previous+1) or row["id"]!=event_id(feed["stream"],seq):
            raise ValueError("shared event sequence")
        if row["kind"] not in KINDS: raise ValueError("shared event kind")
        limit=1 if row["kind"]=="layout_changed" else 4
        if any(type(row[k]) is not int or not 0<=row[k]<=limit for k in ("before","after")):
            raise ValueError("shared event value")
        stamp=row["sampledAt"]
        if type(stamp) not in (int,float) or not math.isfinite(stamp) or stamp<=0: raise ValueError("shared event time")
        previous=seq
    return {"stream":feed["stream"],"events":[dict(row) for row in rows]}
