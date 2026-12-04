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
        if not any(e.get("type")=="creature.life.death" and e.get("uuid")==uid
                   and e.get("sharedRequest")==request and e.get("sharedMeal")==tag
                   for e in capture.native_events(after)):
            raise ValueError("capture meal death event binding")

def check_journal(db,current,b,kind):
    tag=bind_offer(b)
    if tag is None or kind not in ("resource_debit","resource_credit"): return
    from . import shared_contact as contact
    role="contact_result" if kind=="resource_debit" else "contact_attempt"
    old=contact.existing(db,role,tag["request"])
    if old is None: raise ValueError("capture meal missing local signed contact")
    d,o,r,_=contact.verify(old)
    if (o["purpose"]!="capture" or (o["source"],o["sourceScope"],o["target"],o["targetScope"],o["actor"],o["victim"])!=
            (tag["recipient"],tag["recipientScope"],tag["donor"],tag["donorScope"],tag["actor"],tag["victim"])
            or tag["expiresAt"]!=d["at"]+120.0 or role=="contact_result" and r["outcome"]!="hit"):
        raise ValueError("capture meal signed contact binding")
