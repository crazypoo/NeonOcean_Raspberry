"""Native capture admission, not an executable remote death command.

The target-owned V2 frame binds one pending intent to the exact local
resident. The native lifecycle engine consumes it at most once from a
committed head. Admission never moves mass or decrements health.
"""
from copy import deepcopy
import math

def enabled(data):
    e=data["ecology"];l=data["life"]
    return l.get("mode")=="natural" and l.get("natural_death") is True and e.get("lethal_predation") is True

def target_ready(data,row,actor):
    from .shared_boundary_encounter import PURSUIT_PREY
    return (enabled(data) and actor=="orca" and row["spec"]["id"] in PURSUIT_PREY
            and row["spec"].get("shape")=="seal" and not row.get("sharedCapture")
            and not row.get("environment_risk") and not row.get("air_risk")
            and not row.get("brooding") and not row.get("partner_uuid"))

def strike_power(row):
    value=row.get("genome",{}).get("boldness")
    if type(value) not in (float,int) or not math.isfinite(value) or not 0<=value<=1:
        raise ValueError("capture source boldness")
    return 8.0+8.0*float(value)

def admit(data,row,d,b,now):
    if not target_ready(data,row,b["actorSpecies"]): return data,"miss"
    result=deepcopy(data);result.pop("commitJournal",None)
    target=next(c for c in result["world"]["creatures"] if c["uuid"]==row["uuid"])
    target["sharedCapture"]={"version":1,"request":b["id"],"source":b["source"],"actor":b["actor"],
                             "species":b["targetSpecies"],"side":"left" if b["source"]<b["target"] else "right",
                             "contactY":d["position"][1],"power":d["strikePower"],
                             "expiresAt":min(b["expiresAt"],d["at"]+20.0)}
    result["world"].get("lifeSummaries",{}).pop(row["uuid"],None)
    return result,"hit"

def intents(data):
    return {c["uuid"]:c["sharedCapture"] for c in data["world"]["creatures"] if "sharedCapture" in c}

def validate_change(current,after,event):
    before=intents(current)
    for uid,intent in intents(after).items():
        if before.get(uid)==intent: continue
        if not event or event.get("kind")!="contact_result":
            raise ValueError("native capture intent requires signed target result")
        b=event["attempt"]["body"]["offer"]["body"]
        if b.get("purpose")!="capture" or b["victim"]!=uid or b["id"]!=intent.get("request"):
            raise ValueError("native capture target binding")
