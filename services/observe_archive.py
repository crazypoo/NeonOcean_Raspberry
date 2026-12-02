"""OBSERVE read-only individual archive over an existing committed snapshot.

No new biological history, inferred causes, pictures, or second life owner.
The outbox is bounded and may have pruned prior events; absence is not proof
of absence. Only presentation-safe fixed event kinds and numeric times leave
the server; no free-form text, partner identity or raw payload.
"""
import math
from .background_events import identity

KINDS=("creature.life.birth","creature.life.arrival","creature.life.milestone",
       "creature.life.courtship","creature.life.brood","creature.life.mutation",
       "creature.life.rest","creature.life.sex_change","creature.life.egg_handoff")
LIMIT=12
def number(x,lo=0,hi=1e15):
    return x if type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi else None

def project(db,data,snapshot_id,uid,record):
    life=data["life"]
    row=life["lineage"].get(uid)
    if row is None and record.get("species_id") is not None:
        row=record
    if not isinstance(row,dict): return None
    resident=next((c for c in data["world"]["creatures"] if c.get("uuid")==uid),None)
    if resident is not None and (row.get("death_at") is not None or row.get("removed_at") is not None):
        return None
    clock=number(life.get("clock"))
    if clock is None: return None
    dead=number(row.get("death_at"))
    removed=number(row.get("removed_at"))
    born=number(row.get("born_at"))
    if dead is not None and removed is not None: return None
    if any(t is not None and t>clock for t in (born,dead,removed)): return None
    state="living" if resident is not None else "deceased" if dead is not None else "migrated" if removed is not None and row.get("migration_to") else "removed" if removed is not None else "unknown"
    current=None
    if resident is not None:
        age=number(resident.get("age_seconds"))
        health=number(resident.get("health"),0,100)
        visual=data["world"].get("visuals",{}).get(uid,{})
        growth=number(visual.get("growth"),0,10) if isinstance(visual,dict) else None
        stage=resident.get("stage")
        if age is not None and health is not None and stage in ("juvenile","adult","elder","subadult"):
            current={"ageSeconds":age,"healthIndex":health,"stage":stage,"growthFactor":growth}
    # SQLite outbox is the existing durable bounded event owner. Pin the
    # snapshot and use ONLY the exact subject, including after death.
    present=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='background_event_outbox'").fetchone()
    if not present: return None
    slots=",".join("?" for _ in KINDS)
    where="snapshot_id<=? AND lower(creature)=? AND kind IN ("+slots+")"
    params=(snapshot_id,uid.lower(),*KINDS)
    total=db.execute("SELECT COUNT(*) FROM background_event_outbox WHERE "+where,params).fetchone()[0]
    rows=db.execute("SELECT event_key,kind,creature,sequence,life_time FROM background_event_outbox WHERE "+where+" ORDER BY id DESC LIMIT ?",(*params,LIMIT)).fetchall()
    events=[]
    for key,kind,subject,sequence,at in rows:
        if identity(kind,subject,sequence,at) is None or number(at) is None or at>clock:
            continue
        events.append({"kind":kind,"sequence":sequence,"lifeTime":at})
    return {"version":1,"scope":"retained_committed_simulation","lifeClock":clock,
            "state":state,"bornAt":born,"deathAt":dead,"removedAt":removed,
            "ageAtDeath":number(row.get("age_at_death")),
            "arrivedFromWorld":bool(row.get("migration_from")),"departedToWorld":bool(row.get("migration_to")),
            "current":current,"events":events,"retainedTotal":total,"historyComplete":False}
