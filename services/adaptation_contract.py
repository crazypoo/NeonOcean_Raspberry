"""Optional exact experimental adaptation save section; never authorizes activation."""
from .cognition_contract import f64
from .capacity_contract import RELEASE_RESIDENTS

PILOTS=frozenset(("clownfish","neon_fish","seahorse"))
SCORES=frozenset(["saltCandidate","oxygenCandidate","pressureLoad","nutritionLoad","avoidanceCandidate","foragingCandidate","localDanger","localFood"])
def validate(section,world):
    if section is None:
        return
    if (not isinstance(section,dict) or set(section)!={"version","rows"}
            or type(section["version"]) not in (int,float) or section["version"]!=1
            or not isinstance(section["rows"],dict) or len(section["rows"])>RELEASE_RESIDENTS):
        raise ValueError("adaptation envelope")
    # Renderer additionally verifies the exact canonical bundled spec.
    live={}
    for c in world.get("creatures",[]):
        if not isinstance(c,dict) or not isinstance(c.get("uuid"),str) or not isinstance(c.get("spec"),dict):
            continue
        if c["spec"].get("id") in PILOTS and type(c.get("health")) in (int,float) and c["health"]>0:
            live[c["uuid"]]=c
    for uid,row in section["rows"].items():
        if not isinstance(uid,str) or not 1<=len(uid)<=128 or uid not in live or not isinstance(row,dict) or set(row)!=SCORES:
            raise ValueError("adaptation owner or fields")
        for value in row.values():
            if not 0<=f64(value)<=1:
                raise ValueError("adaptation score")

def detach_migrant(source,destination,uid):
    # The experiment includes world-local experience and exposure; do not
    # retain source rows or carry regional scores to a different world.
    for data in (source,destination):
        validate(data.get("adaptation"),data["world"])
    if source.get("adaptation") is not None:
        source["adaptation"]["rows"].pop(uid,None)
