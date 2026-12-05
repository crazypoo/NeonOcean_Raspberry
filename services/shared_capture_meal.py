"""Provenance for real carcass material, never a synthetic feeding credit.

A native death may produce one tagged retained particle. The existing
organic escrow transfers that exact particle to the original hunter's
owner. Expiry releases it to the ordinary detritus cycle.
"""
from copy import deepcopy
import math
from . import shared_contract as wire
from .scale_roster import UUID

FIELDS={"version","request","actor","victim","recipient","recipientScope","donor","donorScope","expiresAt","phase"}

def valid(tag):
    if (not isinstance(tag,dict) or set(tag)!=FIELDS or tag["version"]!=1
            or not all(wire.hex64(tag[k]) for k in ("request","recipient","recipientScope","donor","donorScope"))
            or tag["recipient"]==tag["donor"] or tag["actor"]==tag["victim"]
            or not all(isinstance(tag[k],str) and UUID.fullmatch(tag[k]) for k in ("actor","victim"))
            or type(tag["expiresAt"]) not in (int,float) or not math.isfinite(tag["expiresAt"])
            or not 0<tag["expiresAt"]<=253402300799 or tag["phase"] not in ("donor","arrived")):
        raise ValueError("capture meal provenance")
    return tag

def tag_for(intent,uid):
    if not all(k in intent for k in ("recipientScope","donor","donorScope","mealExpiresAt")): return None
    return valid({"version":1,"request":intent["request"],"actor":intent["actor"],"victim":uid,
                  "recipient":intent["source"],"recipientScope":intent["recipientScope"],
                  "donor":intent["donor"],"donorScope":intent["donorScope"],
                  "expiresAt":intent["mealExpiresAt"],"phase":"donor"})

def tagged_rows(rows):
    return [valid(p["before"]["sharedMeal"]) for p in rows if "sharedMeal" in p["before"]]

def bind_offer(b):
    if b["kind"]!="organic": return None
    tags=tagged_rows(b["rows"])
    if not tags: return None
    if len(tags)!=1 or len(b["rows"])!=1 or b["rows"][0]["kind"]!="carcass":
        raise ValueError("capture meal exclusive particle")
    tag=tags[0]
    if (tag["phase"]!="donor" or (tag["donor"],tag["donorScope"],tag["recipient"],tag["recipientScope"])!=
            (b["source"],b["sourceScope"],b["target"],b["targetScope"]) or b["issuedAt"]>=tag["expiresAt"]):
        raise ValueError("capture meal offer owner or expiry")
    return tag

def available_recipient(data,tag):
    return any(c["uuid"]==tag["actor"] and c["spec"]["id"]=="orca" and c.get("stage")=="adult"
               and not c.get("protected") and not c.get("favorite") and not c.get("companion_name")
               and float(c.get("health",0))>0 and float(c.get("satiety",100))<85
               for c in data["world"]["creatures"])

def particles(data):
    rows={}
    for p in data["ecology"]["detritus"]:
        if "sharedMeal" not in p: continue
        tag=valid(p["sharedMeal"])
        if p["kind"]!="carcass" or tag["request"] in rows:
            raise ValueError("capture meal duplicate or particle kind")
        rows[tag["request"]]=p
    return rows

def validate_allocation(event):
    """Recompute the native retained-carcass split; older evidence stays readable."""
    a=event.get("sharedMealAllocation")
    if a is None: return None
    fields={"version","openingBody","localCaptured","retained","directed","ordinary","slotsBefore"}
    if (not isinstance(a,dict) or set(a)!=fields or a["version"]!=1
            or event.get("type")!="creature.life.death" or event.get("sharedOutcome")!="killed"
            or "sharedMeal" not in event or type(a["slotsBefore"]) not in (int,float)
            or not math.isfinite(a["slotsBefore"]) or int(a["slotsBefore"])!=a["slotsBefore"]
            or not 0<=a["slotsBefore"]<=96):
        raise ValueError("native capture meal allocation shape")
    valid(event["sharedMeal"])
    for k in fields-{"version","slotsBefore"}:
        if type(a[k]) not in (int,float) or not math.isfinite(a[k]) or a[k]<0:
            raise ValueError("native capture meal allocation number")
    body,local,retained,directed,ordinary=(a[k] for k in ("openingBody","localCaptured","retained","directed","ordinary"))
    cooperation=event.get("sharedCooperation")
    count=len(cooperation["members"]) if cooperation is not None else 0
    expected_local=body*.65*count/(count+1)
    if (not math.isclose(local,expected_local,rel_tol=1e-8,abs_tol=1e-8)
            or retained>25 or a["slotsBefore"]==96 and retained!=0):
        raise ValueError("native capture meal allocation budget")
    expected=math.floor(min(retained,max(0.,body*.65-local))*1000000.)/1000000.
    if expected<.001 or a["slotsBefore"]==95 and retained>expected: expected=0.
    if (not math.isclose(directed,expected,rel_tol=0,abs_tol=1e-9)
            or not math.isclose(ordinary,retained-directed,rel_tol=0,abs_tol=1e-9)):
        raise ValueError("native capture meal allocation conservation")
    return a


def validate_change(current,after,event):
    old=particles(current)
    from . import shared_capture_intent as capture
    intents=capture.intents(current)
    for request,p in particles(after).items():
        tag=p["sharedMeal"]
        previous=old.get(request)
        if previous is not None:
            if previous["sharedMeal"]!=tag or float(p["amount"])>float(previous["amount"])+1e-9:
                raise ValueError("capture meal identity or mass changed")
            continue
        if event is not None:
            # The resource journal independently recomputes the exact
            # signed debit, credit and refund candidate before commit.
            if event.get("kind") not in ("resource_credit","resource_refund"):
                raise ValueError("capture meal requires native death or organic credit")
            continue
        uid=tag["victim"];intent=intents.get(uid)
        row=after["life"]["lineage"].get(uid,{})
        if (intent is None or tag_for(intent,uid)!=tag or uid in capture.intents(after)
                or row.get("death_at") is None or row.get("death_cause")!="predation"
                or row.get("sharedCaptureOrigin")!=capture.origin(intent,uid)):
            raise ValueError("capture meal lacks consumed native death intent")
        matches=[e for e in capture.native_events(after) if e.get("type")=="creature.life.death" and e.get("uuid")==uid
                 and e.get("sharedRequest")==request and e.get("sharedMeal")==tag]
        if len(matches)!=1:
            raise ValueError("capture meal death event binding")
        allocation=validate_allocation(matches[0])
        if allocation is not None and (allocation["directed"]<=0 or float(p["amount"])>allocation["directed"]+1e-9):
            raise ValueError("capture meal exceeds native directed allocation")

def project_history(groups,b,kind):
    """Project the existing signed resource journal by native capture ID."""
    tag=bind_offer(b)
    if tag is None: return
    group=groups.setdefault(tag["request"],{"tag":tag,"transfers":{}})
    if group["tag"]!=tag: raise ValueError("capture meal historical provenance conflict")
    roles=group["transfers"].setdefault(b["id"],set())
    if kind in roles: raise ValueError("capture meal duplicate history role")
    roles.add(kind)


def verify_history(groups):
    """A V1 directed carcass can be credited once; a refunded debit may retry."""
    for group in groups.values():
        transfers=group["transfers"].values()
        if sum("resource_debit" in r and "resource_refund" not in r for r in transfers)>1:
            raise ValueError("capture meal multiple unrefunded debits")
        if sum("resource_credit" in r for r in transfers)>1:
            raise ValueError("capture meal multiple credits")


def check_history(db,b,kind,auth):
    """Include compressed terminal history, even after the particle is consumed."""
    import json
    from . import shared_resource_archive as archive, shared_resource_journal as resource
    from . import shared_v2_store as v2, shared_transaction as tx
    tag=bind_offer(b)
    groups={}
    for id,role,subject,raw,digest,_ in archive.logical_rows(db,v2.TABLE):
        if role not in resource.KINDS: continue
        value=json.loads(raw)
        offered=value["debit"]["body"]
        if role!="resource_cancel": offered=offered["offer"]["body"]
        old_tag=bind_offer(offered)
        if old_tag is None or old_tag["request"]!=tag["request"]: continue
        if v2.sha(raw)!=digest or tx.canonical(value)!=raw or (value["id"],value["kind"],value["subject"])!=(id,role,subject):
            raise ValueError("capture meal retained resource journal integrity")
        verified,_,historical_pins=resource.verify(value)
        resource.bind_owner(value,verified,historical_pins,auth)
        project_history(groups,verified,role)
    project_history(groups,b,kind)
    verify_history(groups)


def check_journal(db,current,b,kind,pins):
    tag=bind_offer(b)
    if tag is None or kind not in ("resource_debit","resource_credit"): return
    from . import shared_contact as contact, shared_resource_journal as resource
    from . import shared_v2_store as v2, shared_capture_receipt as receipt
    auth=resource.enrollment(db)
    role="contact_result" if kind=="resource_debit" else "contact_attempt"
    old=contact.existing(db,role,tag["request"])
    if old is None: raise ValueError("capture meal missing local signed contact")
    d,o,r,historical_pins=contact.verify(old,auth)
    if (historical_pins!=pins or o["purpose"]!="capture" or (o["source"],o["sourceScope"],o["target"],o["targetScope"],o["actor"],o["victim"])!=
            (tag["recipient"],tag["recipientScope"],tag["donor"],tag["donorScope"],tag["actor"],tag["victim"])
            or tag["expiresAt"]!=d["at"]+120.0 or role=="contact_result" and r["outcome"]!="hit"):
        raise ValueError("capture meal signed contact binding")
    if kind=="resource_debit":
        expected={"request":tag["request"],"actor":tag["actor"],"target":tag["victim"]}
        if (any(c["uuid"]==tag["victim"] for c in current["world"]["creatures"])
                or receipt.death_evidence(db,current,tag["victim"],expected,v2.head(db)[0]) is None):
            raise ValueError("capture meal requires committed native death")
    check_history(db,b,kind,auth)
