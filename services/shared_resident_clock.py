"""Owner-local resident clock rebasing shared by offline and V2 migration.

Life age, genetics, health and accumulated biological durations are not
absolute simulation clocks. Only authored timestamp fields are translated.
Active combat destinations are world-local geometry and cannot travel.
"""
import math

CLOCK_FIELDS={
    "life":(("cooldown_until","deadline"),("last_life_event","history"),("reproductive_ready_at","optional_deadline")),
    "ecology":(("next_excretion","optional_deadline"),("combat_recover_until","optional_deadline"),("combat_strike_until","optional_deadline")),
    "world":(("last_expression","history"),("last_action","history")),
}

def number(value):
    if type(value) not in (int,float) or not math.isfinite(value):
        raise ValueError("shared resident clock value")
    return float(value)

def snapshot_clocks(data):
    return {"life":number(data["life"]["clock"]),"ecology":number(data["ecology"]["clock"]),
            "world":number(data["world"]["elapsed"])}

def rebase(resident,source,target):
    if set(source)!=set(CLOCK_FIELDS) or set(target)!=set(CLOCK_FIELDS):
        raise ValueError("shared resident clock domains")
    for domain,fields in CLOCK_FIELDS.items():
        old,new=number(source[domain]),number(target[domain])
        if min(old,new)<0: raise ValueError("shared resident negative clock")
        for field,kind in fields:
            if field not in resident: continue
            stamp=number(resident[field])
            if kind=="optional_deadline" and stamp<=0: continue
            relative=stamp-old
            resident[field]=new+(relative if kind=="history" else max(0.0,relative))
    resident.pop("combat_retreat_pos",None)
    # A rendezvous refers to a local resident and local clock, never a
    # permission that can be copied across another ownership transfer.
    resident.pop("sharedRendezvous",None)
    resident.pop("sharedSchool",None)
    resident.pop("sharedCapture",None)
    resident.pop("sharedGroup",None)
    resident.pop("sharedGroupProposal",None)
    resident.pop("sharedGroupLinks",None)
    resident.pop("sharedTerritoryClaim",None)
    return resident
