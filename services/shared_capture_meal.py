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

def weighted_entitlements(total,rows,subjects):
    weights={}
    if not isinstance(rows,list) or len(rows)!=len(subjects):
        raise ValueError("native weighted participant count")
    for r in rows:
        if (not isinstance(r,dict) or set(r)!={"subject","units"} or r["subject"] not in subjects
                or r["subject"] in weights or type(r["units"]) not in (int,float)
                or not math.isfinite(r["units"]) or int(r["units"])!=r["units"]
                or not 0<=r["units"]<=100000000):
            raise ValueError("native weighted participant evidence")
        weights[r["subject"]]=int(r["units"])
    denominator=sum(weights.values())
    if not 0<denominator<=100000000: raise ValueError("native weighted damage total")
    values={k:total*w//denominator for k,w in weights.items()}
    order=sorted((k for k,w in weights.items() if w),key=lambda k:(-(total*weights[k]%denominator),k))
    for k in order[:total-sum(values.values())]: values[k]+=1
    return values


def validate_allocation(event):
    """Recompute the native retained-carcass split; older evidence stays readable."""
    a=event.get("sharedMealAllocation")
    if a is None: return None
    fields={"version","openingBody","localCaptured","retained","directed","ordinary","slotsBefore"}
    weighted_fields={"contributions","remoteParticipant","remoteUnits"}
    if (not isinstance(a,dict) or not (a.get("version")==1 and set(a)==fields or a.get("version")==2 and set(a)==fields|weighted_fields)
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
    expected_units=None
    if a["version"]==2:
        tag=event["sharedMeal"]
        remote=a["remoteParticipant"]
        if (not isinstance(remote,dict) or set(remote)!={"owner","scope","subject","actionDigest","shareId"}
                or (remote["owner"],remote["scope"],remote["subject"])!=(tag["recipient"],tag["recipientScope"],tag["actor"])
                or not wire.hex64(remote["actionDigest"]) or remote["shareId"]!=share_identity(tag)
                or body>10000.00000001 or not cooperation):
            raise ValueError("native weighted remote share identity")
        ids=set(cooperation["members"])
        entitlement=weighted_entitlements(math.floor(body*.65*1000000),a["contributions"],ids|{tag["actor"]})
        expected_local=sum(entitlement[k] for k in ids)/1000000.
        expected_units=min(entitlement[tag["actor"]],math.floor(retained*1000000))
    if (not math.isclose(local,expected_local,rel_tol=1e-8,abs_tol=1e-8)
            or retained>25 or a["slotsBefore"]==96 and retained!=0):
        raise ValueError("native capture meal allocation budget")
    expected=expected_units/1000000. if expected_units is not None else math.floor(min(retained,max(0.,body*.65-local))*1000000.)/1000000.
    if expected<.001 or a["slotsBefore"]==95 and retained>expected: expected=0.
    if a["version"]==2 and (type(a["remoteUnits"]) not in (int,float) or a["remoteUnits"]!=round(expected*1000000)):
        raise ValueError("native weighted share units")
    if (not math.isclose(directed,expected,rel_tol=0,abs_tol=1e-9)
            or not math.isclose(ordinary,retained-directed,rel_tol=0,abs_tol=1e-9)):
        raise ValueError("native capture meal allocation conservation")
    return a


def validate_settlement(value):
    """A durable native material receipt, not a remote contribution claim."""
    fields={"version","meal","allocation","localNutrition"}
    if (not isinstance(value,dict) or set(value) not in (fields,fields|{"certifiedCapture"})
            or type(value["version"]) not in (int,float) or value["version"]!=1):
        raise ValueError("capture settlement shape")
    meal=valid(value["meal"])
    if meal["phase"]!="donor": raise ValueError("capture settlement donor phase")
    rows=value["localNutrition"]
    if not isinstance(rows,list) or len(rows)>3:
        raise ValueError("capture settlement local participant budget")
    ids=[];consumed=[]
    for row in rows:
        if (not isinstance(row,dict) or set(row)!={"subject","consumed","assimilated","gut","overflow"}
                or not isinstance(row["subject"],str) or not UUID.fullmatch(row["subject"])
                or row["subject"] in (meal["actor"],meal["victim"]) or row["subject"] in ids):
            raise ValueError("capture settlement local participant")
        ids.append(row["subject"])
        amounts=[row[k] for k in ("consumed","assimilated","gut","overflow")]
        if any(type(n) not in (int,float) or not math.isfinite(n) or n<0 for n in amounts):
            raise ValueError("capture settlement material number")
        if not math.isclose(amounts[0],math.fsum(amounts[1:]),rel_tol=1e-9,abs_tol=1e-9):
            raise ValueError("capture settlement local material conservation")
        consumed.append(amounts[0])
    a=validate_allocation({"type":"creature.life.death","sharedOutcome":"killed","sharedMeal":meal,
        "sharedCooperation":{"members":ids} if ids else None,"sharedMealAllocation":value["allocation"]})
    if a is None or not math.isclose(math.fsum(consumed),a["localCaptured"],rel_tol=1e-9,abs_tol=1e-9):
        raise ValueError("capture settlement local total")
    if a["version"]==2:
        if "certifiedCapture" not in value: raise ValueError("weighted settlement requires certificate")
        entitlements=weighted_entitlements(math.floor(a["openingBody"]*.65*1000000),a["contributions"],set(ids)|{meal["actor"]})
        if any(not math.isclose(row["consumed"],entitlements[row["subject"]]/1000000.,rel_tol=0,abs_tol=1e-9) for row in rows):
            raise ValueError("native weighted local nutrition binding")
    if "certifiedCapture" in value:
        binding=value["certifiedCapture"]
        if (not isinstance(binding,dict) or set(binding)!={"certificate","planDigest","localMembers","expiresAt"}
                or not wire.hex64(binding["certificate"]) or not wire.hex64(binding["planDigest"])
                or not ids or binding["localMembers"]!=sorted(ids)
                or type(binding["expiresAt"]) not in (int,float) or not math.isfinite(binding["expiresAt"])
                or not 0<binding["expiresAt"]<=meal["expiresAt"]):
            raise ValueError("capture settlement certified participant binding")
        from .shared_v2_capsule import hash_value
        if binding["certificate"]!=hash_value({"domain":"cooperative-plan-journal-v1","request":meal["request"]}):
            raise ValueError("capture settlement certificate identity")
    return value


def settlement_from_event(event):
    if "sharedLocalNutrition" not in event: return None
    value={"version":1,"meal":event.get("sharedMeal"),
        "allocation":event.get("sharedMealAllocation"),"localNutrition":event["sharedLocalNutrition"]}
    if "sharedCertifiedCapture" in event: value["certifiedCapture"]=event["sharedCertifiedCapture"]
    value=validate_settlement(value)
    expected=event.get("sharedCooperation",{}).get("members",[])
    if [r["subject"] for r in value["localNutrition"]]!=expected:
        raise ValueError("capture settlement execution participant binding")
    return value


def validate_retained_settlements(db,current,after):
    """Once committed, the receipt is immutable including across pruning."""
    from . import shared_v2_store as v2
    from .world_store import archived_lineage
    head=v2.head(db)[0]
    new=after["life"]["lineage"]
    for uid,row in current["life"]["lineage"].items():
        prior=row.get("sharedCaptureSettlement")
        if prior is None: continue
        validate_settlement(prior)
        later=new.get(uid)
        if later is None: later=archived_lineage(db,uid,current,head)
        if (not later or later.get("sharedCaptureSettlement")!=prior
                or later.get("sharedCaptureOrigin")!=row.get("sharedCaptureOrigin")
                or later.get("death_at")!=row.get("death_at")
                or later.get("death_cause")!="predation"):
            raise ValueError("capture settlement terminal lineage changed")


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

def share_identity(tag):
    """Same deterministic ID as the cooperative allocation contract.

    Legacy V1 tags remain limited to one directed share per request.
    A future multi-share tag must prove its complete native settlement;
    merely changing the recipient must never unlock another credit.
    """
    from .shared_v2_capsule import hash_value
    tag=valid(tag)
    return hash_value({"domain":"cooperative-meal-share-v1","request":tag["request"],
                       "owner":tag["recipient"],"scope":tag["recipientScope"],"subject":tag["actor"]})


def project_history(groups,b,kind,receipt=None):
    """Project the existing signed resource journal by native capture ID."""
    tag=bind_offer(b)
    if tag is None: return
    share=share_identity(tag)
    group=groups.setdefault(tag["request"],{"tag":tag,"shareId":share,"transfers":{},"receipts":{}})
    if group["tag"]!=tag or group["shareId"]!=share: raise ValueError("capture meal historical provenance conflict")
    roles=group["transfers"].setdefault(b["id"],set())
    if kind in roles: raise ValueError("capture meal duplicate history role")
    if receipt is not None:
        if (receipt.share_id!=share or receipt.transaction_id!=b["id"] or receipt.kind!=kind
                or not wire.hex64(receipt.event_id) or not wire.hex64(receipt.event_digest)
                or receipt.mass!=b.get("mass") or type(receipt.mass) not in (int,float)
                or not math.isfinite(receipt.mass) or receipt.mass<=0):
            raise ValueError("capture share receipt binding")
        legs=group["receipts"].setdefault(b["id"],{})
        if any(prior.mass!=receipt.mass for prior in legs.values()):
            raise ValueError("capture share terminal mass mismatch")
        legs[kind]=receipt
    roles.add(kind)


def verify_history(groups):
    """A V1 directed carcass can be credited once; a refunded debit may retry."""
    for group in groups.values():
        transfers=group["transfers"].values()
        if sum("resource_debit" in r and "resource_refund" not in r for r in transfers)>1:
            raise ValueError("capture meal multiple unrefunded debits")
        if sum("resource_credit" in r for r in transfers)>1:
            raise ValueError("capture meal multiple credits")


def check_history(db,b,kind,auth,receipt=None):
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
        project_history(groups,verified,role,resource.capture_receipt(value,verified))
    project_history(groups,b,kind,receipt)
    verify_history(groups)


def check_journal(db,current,b,kind,pins,*,history_checked=False):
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
        retained=receipt.settlement_evidence(db,current,tag["victim"],expected,v2.head(db)[0])
        if retained is not None and (retained["meal"]!=tag
                or b["mass"]>retained["allocation"]["directed"]+1e-9):
            raise ValueError("capture meal exceeds retained native settlement")
        if retained is not None and "certifiedCapture" in retained:
            from . import shared_group_decision as decision, shared_v2_capsule as cap
            binding=retained["certifiedCapture"]
            if retained["allocation"]["version"]==2 and retained["allocation"]["remoteParticipant"]["actionDigest"]!=cap.hash_value(d):
                raise ValueError("capture settlement paid action digest changed")
            certificate=v2.existing(db,binding["certificate"],decision.COOPERATIVE_KIND)
            if certificate is None:
                raise ValueError("capture settlement missing retained certificate")
            plan=decision.verify_plan_event(certificate,auth)
            if (cap.hash_value(plan)!=binding["planDigest"] or plan["request"]!=tag["request"]
                    or plan["target"]["subject"]!=tag["victim"]
                    or plan["target"]["owner"]!=tag["donor"]
                    or plan["target"]["scope"]!=tag["donorScope"]
                    or not any(m["subject"]==tag["actor"] and m["owner"]==tag["recipient"]
                        and m["scope"]==tag["recipientScope"] for m in plan["members"])
                    or sorted(m["subject"] for m in plan["members"] if m["owner"]==tag["donor"])!=binding["localMembers"]):
                raise ValueError("capture settlement certificate changed")
    if not history_checked: check_history(db,b,kind,auth)
