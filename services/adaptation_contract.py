"""Optional exact experimental adaptation save section; never authorizes activation."""
from .cognition_contract import f64
from .capacity_contract import runtime_limit

PILOTS=frozenset(("clownfish","neon_fish","seahorse"))
SCORES=frozenset(["saltCandidate","oxygenCandidate","pressureLoad","nutritionLoad","avoidanceCandidate","foragingCandidate","localDanger","localFood"])
def validate(section,world,limit=None):
    if limit is None:
        limit=runtime_limit()
    if section is None:
        return
    if (not isinstance(section,dict) or set(section)!={"version","rows"}
            or type(section["version"]) not in (int,float) or section["version"] not in (1,2)
            or not isinstance(section["rows"],dict) or type(limit) is not int or len(section["rows"])>limit):
        raise ValueError("adaptation envelope")
    # Renderer additionally verifies the exact canonical bundled spec.
    live={}
    for c in world.get("creatures",[]):
        if not isinstance(c,dict) or not isinstance(c.get("uuid"),str) or not isinstance(c.get("spec"),dict):
            continue
        if c["spec"].get("id") in PILOTS and type(c.get("health")) in (int,float) and c["health"]>0:
            live[c["uuid"]]=c
    fields=SCORES | {"saltDirection"} if section["version"]==2 else SCORES
    for uid,row in section["rows"].items():
        if not isinstance(uid,str) or not 1<=len(uid)<=128 or uid not in live or not isinstance(row,dict) or set(row)!=fields:
            raise ValueError("adaptation owner or fields")
        for key in SCORES:
            if not 0<=f64(row[key])<=1:
                raise ValueError("adaptation score")
        if section["version"]==2:
            direction=f64(row["saltDirection"])
            if direction not in (-1,0,1) or (f64(row["saltCandidate"])==0)!=(direction==0):
                raise ValueError("adaptation salt direction")

def detach_migrant(source,destination,uid):
    # The experiment includes world-local experience and exposure; do not
    # retain source rows or carry regional scores to a different world.
    for data in (source,destination):
        validate(data.get("adaptation"),data["world"])
    if source.get("adaptation") is not None:
        source["adaptation"]["rows"].pop(uid,None)
