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

def guard_power(row):
    # Bounded protective-interception strength derived from the exact
    # paid source head; independent of any invented remote health changes.
    return .08+.22*((strike_power(row)-8.)/8.)


def admit(data,row,d,b,now,*,cooperative=None):
    if not target_ready(data,row,b["actorSpecies"]): return data,"miss"
    result=deepcopy(data);result.pop("commitJournal",None)
    target=next(c for c in result["world"]["creatures"] if c["uuid"]==row["uuid"])
    target["sharedCapture"]={"version":1,"request":b["id"],"source":b["source"],"actor":b["actor"],
                             "species":b["targetSpecies"],"side":"left" if b["source"]<b["target"] else "right",
                             "contactY":d["position"][1],"power":d["strikePower"],
                             "expiresAt":min(b["expiresAt"],d["at"]+20.0)}
    # Older detached fixtures and already-admitted intents remain ordinary
    # carcasses. Real V2 offers always carry both signed owner scopes.
    if "sourceScope" in b and "targetScope" in b:
        target["sharedCapture"].update(recipientScope=b["sourceScope"],donor=b["target"],donorScope=b["targetScope"],mealExpiresAt=d["at"]+120.0,strikeABI=1)
    if cooperative is not None:
        target["sharedCapture"]["cooperative"]=deepcopy(cooperative)
        target["sharedCapture"]["expiresAt"]=min(target["sharedCapture"]["expiresAt"],cooperative["expiresAt"])
        if "sourceScope" in b and "targetScope" in b:
            from .shared_v2_capsule import hash_value
            from .shared_capture_meal import tag_for,share_identity
            tag=tag_for(target["sharedCapture"],row["uuid"])
            target["sharedCapture"]["remoteParticipant"]={"owner":b["source"],"scope":b["sourceScope"],
                "subject":b["actor"],"actionDigest":hash_value(d),"shareId":share_identity(tag)}
    result["world"].get("lifeSummaries",{}).pop(row["uuid"],None)
    return result,"hit"

def intents(data):
    return {c["uuid"]:c["sharedCapture"] for c in data["world"]["creatures"] if "sharedCapture" in c}

def validate_change(current,after,event):
    before=intents(current)
    for uid,intent in intents(after).items():
        if before.get(uid)==intent: continue
        if event and event.get("kind")=="cooperative_actions":
            from .shared_group_decision import actions_candidate
            if intents(actions_candidate(current,event)).get(uid)!=intent:
                raise ValueError("native aggregate intent binding")
            continue
        if not event or event.get("kind")!="contact_result":
            raise ValueError("native capture intent requires signed target result")
        b=event["attempt"]["body"]["offer"]["body"]
        if b.get("purpose")!="capture" or b["victim"]!=uid or b["id"]!=intent.get("request"):
            raise ValueError("native capture target binding")


NATIVE_KINDS=("creature.eco.shared_injury","creature.life.death","creature.eco.shared_cancelled")

def native_events(data):
    return [e for e in data["life"]["events"] if isinstance(e,dict) and e.get("type") in NATIVE_KINDS and "sharedRequest" in e]

def origin(intent,uid):
    return {"request":intent["request"],"actor":intent["actor"],"target":uid}

def exact_apportion(total,weights):
    """Same integer largest-remainder ordering as capture_apportion."""
    denominator=sum(weights.values())
    if denominator<=0: raise ValueError("native zero participant weight")
    result={k:total*w//denominator for k,w in weights.items()}
    order=sorted((k for k,w in weights.items() if w),key=lambda k:(-(total*weights[k]%denominator),k))
    for k in order[:total-sum(result.values())]: result[k]+=1
    return result


def validate_strike(value,intent,cooperation,defense,outcome):
    """Check target-authoritative measured damage and defense attribution."""
    fields={"version","before","after","unguarded","applied","contributions","defenses"}
    if not isinstance(value,dict) or set(value)!=fields or value["version"]!=1:
        raise ValueError("native strike receipt shape")
    numbers=[value[k] for k in ("before","after","unguarded","applied")]
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in numbers):
        raise ValueError("native strike receipt number")
    before,after,unguarded,applied=numbers
    if (not 0<=after<before<=100 or not 0<applied<=unguarded<=float(intent["power"])*(1.4 if cooperation else 1)+1e-9
            or not math.isclose(after,max(0.,before-applied),rel_tol=0,abs_tol=1e-9)
            or (after==0)!=(outcome=="killed")):
        raise ValueError("native strike vitality transition")
    if cooperation and not math.isclose(cooperation["unguardedDamage"],unguarded,abs_tol=1e-9):
        raise ValueError("native strike cooperation binding")
    if defense:
        if (not math.isclose(defense["unguardedDamage"],unguarded,abs_tol=1e-9)
                or not math.isclose(defense["appliedDamage"],applied,abs_tol=1e-9)):
            raise ValueError("native strike defense binding")
    elif applied!=unguarded: raise ValueError("native strike unearned defense")
    def units(rows,subjects,total):
        if not isinstance(rows,list) or len(rows)!=len(subjects):
            raise ValueError("native strike participant count")
        found={}
        for r in rows:
            if (not isinstance(r,dict) or set(r)!={"subject","units"} or r["subject"] not in subjects
                    or r["subject"] in found or type(r["units"]) not in (int,float) or not math.isfinite(r["units"])
                    or not 0<=r["units"]<=100000000 or int(r["units"])!=r["units"]):
                raise ValueError("native strike participant units")
            found[r["subject"]]=int(r["units"])
        if sum(found.values())!=total: raise ValueError("native strike contribution conservation")
        return found
    total=math.floor((before-after)*1000000+.5)
    local=set(cooperation["members"]) if cooperation else set()
    remote={r["subject"] for r in intent["remoteParticipants"]} if "aggregate" in intent else {intent["actor"]}
    assigned=units(value["contributions"],remote|local,total)
    local_total=(total*2+3)//7 if local else 0
    if sum(assigned[r] for r in remote)!=total-local_total:
        raise ValueError("native strike remote attribution")
    if "aggregate" in intent:
        weights={r["subject"]:math.floor(r["power"]*1000000+.5) for r in intent["remoteParticipants"]}
        if {k:assigned[k] for k in remote}!=exact_apportion(total-local_total,weights):
            raise ValueError("native exact remote contribution")
    prevented=math.floor(max(0.,min(before,unguarded)-(before-after))*1000000+.5)
    guarded=units(value["defenses"],set(defense["members"]) if defense else set(),prevented)
    if intent.get("defenseParticipants"):
        weights={r["subject"]:math.floor(r["power"]*1000000+.5) for r in intent["defenseParticipants"]}
        if guarded!=exact_apportion(prevented,weights): raise ValueError("native exact remote defense contribution")
    return value


def validate_execution(current,after,event):
    # Ordinary native saves may consume but cannot manufacture capture
    # provenance. A single previously committed intent binds the event and
    # any terminal lineage transition. Previously retained events remain
    # observations, not new executions.
    old=intents(current);new=intents(after)
    prior=native_events(current);seen=set();settlements={}
    for e in native_events(after):
        if e in prior: continue
        uid=e.get("uuid");intent=old.get(uid)
        if event is not None or intent is None or uid in new or uid in seen:
            raise ValueError("native capture execution lacks consumed intent")
        if (e.get("sharedRequest"),e.get("sharedActor"),e.get("sharedTarget"))!=(intent["request"],intent["actor"],uid):
            raise ValueError("native capture execution identity")
        outcome="killed" if e["type"]=="creature.life.death" else "not_executed" if e["type"]=="creature.eco.shared_cancelled" else "injured"
        if e.get("sharedOutcome")!=outcome: raise ValueError("native capture execution outcome")
        aggregate=intent.get("aggregate")
        remote=intent.get("remoteParticipants",[])
        if aggregate is not None:
            if e.get("sharedAggregate")!=aggregate or e.get("sharedRemoteParticipants")!=remote:
                raise ValueError("native aggregate action evidence binding")
        elif "sharedAggregate" in e or "sharedRemoteParticipants" in e:
            raise ValueError("native aggregate evidence without intent")
        remote_guards=intent.get("defenseParticipants",[])
        if outcome=="not_executed":
            if (not aggregate or e.get("sharedCancelReason")!="native_admission_rejected"
                    or any(k in e for k in ("sharedStrike","sharedMeal","sharedMeals","sharedAggregateSettlement","sharedDefense","sharedCooperation","sharedCounter","sharedDefenseParticipants","sharedDefenseThreat"))):
                raise ValueError("cooperative cancellation evidence")
            seen.add(uid)
            continue
        if remote_guards:
            if (e.get("sharedDefenseParticipants")!=remote_guards or e.get("sharedDefenseThreat")!=intent["defenseThreat"]):
                raise ValueError("native cooperative defense intent binding")
        elif "sharedDefenseParticipants" in e or "sharedCounter" in e:
            raise ValueError("native defense without authorization")
        cooperation=e.get("sharedCooperation")
        max_damage=16.0
        if cooperation is not None:
            from .scale_roster import UUID
            if not isinstance(cooperation,dict) or set(cooperation)!={"members","teamSize","unguardedDamage"}:
                raise ValueError("native shared hunt evidence shape")
            members=cooperation["members"];damage=cooperation["unguardedDamage"]
            local={c["uuid"]:c for c in current["world"]["creatures"]}
            if (not isinstance(members,list) or not 1<=len(members)<=3
                    or not all(isinstance(m,str) and UUID.fullmatch(m) and m not in (uid,intent["actor"]) and m in local and local[m]["spec"]["id"]=="orca" for m in members)
                    or len(set(members))!=len(members)
                    or type(cooperation["teamSize"]) is not int or cooperation["teamSize"]!=len(members)+(len(remote) if aggregate else 1)
                    or type(damage) not in (int,float) or not math.isfinite(damage)
                    or not 0<damage<=float(intent.get("power",0))*1.4+1e-9
                    or not all(k in intent for k in ("recipientScope","donorScope","donor","mealExpiresAt"))):
                raise ValueError("native shared hunt evidence bounds")
            max_damage=22.4
        certified=intent.get("cooperative")
        actual=e.get("sharedCertifiedCapture")
        if certified is not None:
            if (actual!=certified or (cooperation is None and not aggregate)
                    or sorted(cooperation["members"] if cooperation else [])!=certified["localMembers"]):
                raise ValueError("native certified capture participant binding")
        elif actual is not None:
            raise ValueError("native certified capture without certificate")
        defense=e.get("sharedDefense")
        if defense is not None:
            from .scale_roster import UUID
            if not isinstance(defense,dict) or set(defense)!={"members","unguardedDamage","appliedDamage"}:
                raise ValueError("native capture defense evidence shape")
            members=defense["members"]
            a,b=defense["unguardedDamage"],defense["appliedDamage"]
            if (not isinstance(members,list) or not 1<=len(members)<=3
                    or not all(isinstance(m,str) and UUID.fullmatch(m) and m not in (uid,intent["actor"]) for m in members)
                    or len(set(members))!=len(members)
                    or any(type(v) not in (int,float) or not math.isfinite(v) for v in (a,b))
                    or not 0<b<a<=max_damage+1e-9 or b<a*.35-1e-9
                    or cooperation is not None and abs(a-cooperation["unguardedDamage"])>1e-9):
                raise ValueError("native capture defense evidence bounds")
            # Local live lineage at the opening head is required. A guard
            # can die later in the same simulation interval; it must never
            # be a forged or exported remote identity.
            local={c["uuid"]:c for c in current["world"]["creatures"]}
            remote_ids={r["subject"] for r in remote_guards}
            if remote_guards and set(members)!=remote_ids: raise ValueError("native exact defense roster")
            if any(m not in local and m not in remote_ids for m in members):
                raise ValueError("native capture defense member not local")
            prey=local[uid]
            for m in members:
                if m in remote_ids: continue
                c=local[m];spec=c["spec"]
                if spec["id"]!="humpback_whale" and not (spec["id"]==prey["spec"]["id"] and spec.get("school") is True and spec.get("combat",{}).get("defendGroup") is True):
                    raise ValueError("native capture defense species")
        if remote_guards:
            if defense is None or not math.isclose(defense["appliedDamage"],defense["unguardedDamage"]*(1-min(.65,sum(r["power"] for r in remote_guards))),rel_tol=0,abs_tol=1e-9):
                raise ValueError("native defense actual reduction")
            counter=e.get("sharedCounter")
            threat=intent["defenseThreat"]
            counter_expected=(cooperation is not None and threat in cooperation["members"]
                              and any(r["role"]=="intercept" for r in remote_guards))
            if counter_expected!=(counter is not None): raise ValueError("native counter authority")
            if counter is not None:
                if (not isinstance(counter,dict) or set(counter)!={"subject","before","after"} or counter["subject"]!=threat
                        or any(type(counter[k]) not in (int,float) or not math.isfinite(counter[k]) for k in ("before","after"))
                        or not 0<=counter["after"]<=counter["before"]<=100):
                    raise ValueError("native counter vitality")
                prevented=sum(r["units"] for r in e["sharedStrike"]["defenses"])/1000000.
                expected=max(min(counter["before"],45.),counter["before"]-min(4.,prevented*.5))
                if not math.isclose(counter["after"],expected,rel_tol=0,abs_tol=1e-6):
                    raise ValueError("native counter applied damage")
        if "sharedStrike" in e:
            validate_strike(e["sharedStrike"],intent,cooperation,defense,outcome)
        elif intent.get("strikeABI")==1:
            raise ValueError("native strike receipt required")
        if e.get("sharedRemoteParticipant")!=intent.get("remoteParticipant"):
            raise ValueError("native weighted source action binding")
        if "sharedMealAllocation" in e:
            from .shared_capture_meal import validate_allocation
            allocation=validate_allocation(e)
            if allocation is not None and allocation["version"]==2:
                if (intent.get("remoteParticipant") is None or allocation["remoteParticipant"]!=intent["remoteParticipant"]
                        or allocation["contributions"]!=e["sharedStrike"]["contributions"]
                        or e.get("sharedLocalUnits")!=round(allocation["localCaptured"]*1000000)):
                    raise ValueError("native weighted allocation strike binding")
        if outcome=="killed" and intent.get("remoteParticipant") is not None and e.get("sharedMealAllocation",{}).get("version")!=2:
            raise ValueError("native weighted settlement required")
        from .shared_capture_meal import settlement_from_event, tag_for, aggregate_tags
        settlement=settlement_from_event(e)
        if aggregate and outcome=="killed":
            if (settlement is None or settlement.get("version")!=2
                    or settlement["aggregate"]!=aggregate or settlement["meals"]!=aggregate_tags(intent,uid)
                    or settlement["allocation"]["contributions"]!=e["sharedStrike"]["contributions"]):
                raise ValueError("native aggregate settlement required")
        if settlement is not None:
            if outcome!="killed" or (not aggregate and settlement["meal"]!=tag_for(intent,uid)):
                raise ValueError("native capture settlement intent binding")
            settlements[uid]=settlement
        if outcome=="killed":
            row=after["life"]["lineage"].get(uid,{})
            if row.get("death_at") is None or row.get("death_cause")!="predation" or row.get("sharedCaptureOrigin")!=origin(intent,uid):
                raise ValueError("native capture death lineage")
            if row.get("sharedCaptureSettlement")!=settlement:
                raise ValueError("native capture settlement lineage binding")
        seen.add(uid)
    # No added/rewritten death attribution outside the real native event.
    for uid,row in after["life"]["lineage"].items():
        previous_row=current["life"]["lineage"].get(uid,{})
        if (row.get("sharedCaptureSettlement")!=previous_row.get("sharedCaptureSettlement")
                and (uid not in settlements or row.get("sharedCaptureSettlement")!=settlements[uid])):
            raise ValueError("native capture settlement provenance changed")
        value=row.get("sharedCaptureOrigin")
        previous=current["life"]["lineage"].get(uid,{}).get("sharedCaptureOrigin")
        if value==previous: continue
        if event is not None or uid not in seen or uid not in old or value!=origin(old[uid],uid):
            raise ValueError("native capture lineage provenance changed")
