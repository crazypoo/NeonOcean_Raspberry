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
    if (not isinstance(tag,dict) or not (tag.get("version")==1 and set(tag)==FIELDS or tag.get("version")==2 and set(tag)==FIELDS|{"planRequest","shareId","actionDigest"})
            or not all(wire.hex64(tag[k]) for k in ("request","recipient","recipientScope","donor","donorScope"))
            or tag["recipient"]==tag["donor"] or tag["actor"]==tag["victim"]
            or not all(isinstance(tag[k],str) and UUID.fullmatch(tag[k]) for k in ("actor","victim"))
            or type(tag["expiresAt"]) not in (int,float) or not math.isfinite(tag["expiresAt"])
            or not 0<tag["expiresAt"]<=253402300799 or tag["phase"] not in ("donor","arrived")):
        raise ValueError("capture meal provenance")
    if tag["version"]==2:
        from .shared_v2_capsule import hash_value
        if not all(wire.hex64(tag[k]) for k in ("planRequest","shareId","actionDigest")) or tag["shareId"]!=hash_value({"domain":"cooperative-meal-share-v1","request":tag["planRequest"],"owner":tag["recipient"],"scope":tag["recipientScope"],"subject":tag["actor"]}):
            raise ValueError("aggregate meal share identity")
    return tag

def aggregate_tags(intent,uid):
    return [valid({"version":2,"request":r["actionId"],"planRequest":intent["request"],"shareId":r["shareId"],
        "actionDigest":r["actionDigest"],"actor":r["subject"],"victim":uid,"recipient":r["owner"],
        "recipientScope":r["scope"],"donor":intent["donor"],"donorScope":intent["donorScope"],
        "expiresAt":intent["mealExpiresAt"],"phase":"donor"}) for r in intent["remoteParticipants"]]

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

def history_key(tag):
    # V1 keeps its historical request-wide exclusion; V2 binds the stable
    # share identity even if someone changes the paid action ID or nonce.
    return tag["request"] if tag["version"]==1 else tag["shareId"]


def particles(data):
    rows={}
    for p in data["ecology"]["detritus"]:
        if "sharedMeal" not in p: continue
        tag=valid(p["sharedMeal"])
        key=history_key(tag)
        if p["kind"]!="carcass" or key in rows:
            raise ValueError("capture meal duplicate or particle kind")
        rows[key]=p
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


def validate_aggregate_settlement(value):
    from .shared_v2_capsule import hash_value
    if (not isinstance(value,dict) or set(value)!={"version","aggregate","meals","allocation","localNutrition","certifiedCapture"}
            or value["version"]!=2 or not wire.hex64(value["aggregate"])):
        raise ValueError("aggregate settlement shape")
    meals=value["meals"];a=value["allocation"];rows=value["localNutrition"];binding=value["certifiedCapture"]
    if not isinstance(meals,list) or not 1<=len(meals)<=15 or not isinstance(rows,list) or len(rows)>3:
        raise ValueError("aggregate settlement participant budget")
    for tag in meals:
        valid(tag)
        if tag["version"]!=2 or tag["phase"]!="donor": raise ValueError("aggregate meal type")
    first=meals[0];request=first["planRequest"]
    if (any(tuple(t[k] for k in ("planRequest","victim","donor","donorScope","expiresAt"))!=
            tuple(first[k] for k in ("planRequest","victim","donor","donorScope","expiresAt")) for t in meals)
            or len({t["request"] for t in meals})!=len(meals)
            or len({t["shareId"] for t in meals})!=len(meals)
            or len({t["actor"] for t in meals})!=len(meals)
            or value["aggregate"]!=hash_value({"domain":"cooperative-actions-journal-v1","request":request})):
        raise ValueError("aggregate meal identity")
    if (not isinstance(binding,dict) or set(binding)!={"certificate","planDigest","localMembers","expiresAt"}
            or binding["certificate"]!=hash_value({"domain":"cooperative-plan-journal-v1","request":request})
            or not wire.hex64(binding["planDigest"]) or not binding["expiresAt"]<first["expiresAt"]<=binding["expiresAt"]+120.):
        raise ValueError("aggregate settlement certificate binding")
    ids=[];amounts=[]
    for row in rows:
        if (not isinstance(row,dict) or set(row)!={"subject","consumed","assimilated","gut","overflow"}
                or not isinstance(row["subject"],str) or not UUID.fullmatch(row["subject"])
                or row["subject"] in ids or row["subject"]==first["victim"] or row["subject"] in {t["actor"] for t in meals}):
            raise ValueError("aggregate settlement local identity")
        ids.append(row["subject"])
        values=[row[k] for k in ("consumed","assimilated","gut","overflow")]
        if any(type(n) not in (int,float) or not math.isfinite(n) or n<0 for n in values) or not math.isclose(values[0],math.fsum(values[1:]),abs_tol=1e-9):
            raise ValueError("aggregate local nutrition conservation")
        amounts.append(values[0])
    if sorted(ids)!=binding["localMembers"]: raise ValueError("aggregate local participants")
    fields={"version","openingBody","localCaptured","retained","directed","ordinary","slotsBefore","contributions","shares"}
    if not isinstance(a,dict) or set(a)!=fields or a["version"]!=3:
        raise ValueError("aggregate allocation shape")
    if any(type(a[k]) not in (int,float) or not math.isfinite(a[k]) or a[k]<0 for k in fields-{"version","contributions","shares"}):
        raise ValueError("aggregate allocation numbers")
    slots=a["slotsBefore"];body=a["openingBody"];retained=a["retained"]
    if int(slots)!=slots or slots>96 or body>10000.00000001 or retained>25 or (slots==96 and retained):
        raise ValueError("aggregate allocation bounds")
    entitlement=weighted_entitlements(math.floor(body*.65*1000000),a["contributions"],set(ids)|{t["actor"] for t in meals})
    if any(not math.isclose(n,entitlement[i]/1000000,rel_tol=0,abs_tol=1e-9) for i,n in zip(ids,amounts)) or not math.isclose(a["localCaptured"],math.fsum(amounts),abs_tol=1e-9):
        raise ValueError("aggregate local share budget")
    weights={t["actor"]:entitlement[t["actor"]] for t in meals}
    total=sum(weights.values());available=min(total,math.floor(retained*1000000))
    alloc={k:available*w//total if total else 0 for k,w in weights.items()}
    if total:
        order=sorted((k for k,w in weights.items() if w),key=lambda k:(-(available*weights[k]%total),k))
        for k in order[:available-sum(alloc.values())]: alloc[k]+=1
    alloc={k:v if v>=1000 else 0 for k,v in alloc.items()}
    ordinary=retained-sum(alloc.values())/1000000
    if sum(v>0 for v in alloc.values())+(ordinary>0)>96-slots:
        alloc=dict.fromkeys(alloc,0);ordinary=retained
    expected=[{"shareId":t["shareId"],"units":alloc[t["actor"]]} for t in meals]
    if a["shares"]!=expected or not math.isclose(a["ordinary"],ordinary,abs_tol=1e-9) or not math.isclose(a["directed"],sum(alloc.values())/1000000,abs_tol=1e-9):
        raise ValueError("aggregate share conservation")
    return value


def validate_settlement(value):
    if isinstance(value,dict) and value.get("version")==2: return validate_aggregate_settlement(value)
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
    if "sharedAggregateSettlement" in event: return validate_aggregate_settlement(event["sharedAggregateSettlement"])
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


def validate_change(current,after,event,*,now=None):
    old=particles(current)
    from . import shared_capture_intent as capture
    intents=capture.intents(current)
    closing_particles=particles(after)
    if now is not None:
        for key,p in old.items():
            tag=p["sharedMeal"]
            if tag["version"]!=2 or tag["phase"]!="donor" or now>=tag["expiresAt"]: continue
            # A signed resource debit is independently recomputed against
            # the exact opening particle. No unrelated frame or ecology
            # update can eat, erase or shrink a still-reserved donor share.
            if event is not None and event.get("kind")=="resource_debit":
                offered=event["debit"]["body"]["offer"]["body"]
                if bind_offer(offered)==tag: continue
            closing=closing_particles.get(key)
            if (closing is None or closing["sharedMeal"]!=tag
                    or float(closing["amount"])!=float(p["amount"])):
                raise ValueError("aggregate live donor reservation changed without debit")
    for key,p in closing_particles.items():
        tag=p["sharedMeal"];request=tag["request"]
        previous=old.get(key)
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
        expected_tags=aggregate_tags(intent,uid) if intent and "aggregate" in intent else [tag_for(intent,uid)] if intent else []
        if (intent is None or tag not in expected_tags or uid in capture.intents(after)
                or row.get("death_at") is None or row.get("death_cause")!="predation"
                or row.get("sharedCaptureOrigin")!=capture.origin(intent,uid)):
            raise ValueError("capture meal lacks consumed native death intent")
        if tag["version"]==2:
            settlement=validate_aggregate_settlement(row.get("sharedCaptureSettlement"))
            if tag not in settlement["meals"] or settlement["aggregate"]!=intent["aggregate"]:
                raise ValueError("aggregate meal death binding")
            units=next(s["units"] for s in settlement["allocation"]["shares"] if s["shareId"]==tag["shareId"])
            if not 0<float(p["amount"])<=units/1000000+1e-9 or not units:
                raise ValueError("aggregate meal exceeds native share")
            continue
        matches=[e for e in capture.native_events(after) if e.get("type")=="creature.life.death" and e.get("uuid")==uid
                 and e.get("sharedRequest")==request and e.get("sharedMeal")==tag]
        if len(matches)!=1:
            raise ValueError("capture meal death event binding")
        allocation=validate_allocation(matches[0])
        if allocation is not None and (allocation["directed"]<=0 or float(p["amount"])>allocation["directed"]+1e-9):
            raise ValueError("capture meal exceeds native directed allocation")

    # If a new aggregate death is being saved before escrow expiry, every
    # positive native allocation must be present as the exact reserved
    # material particle. No partial initial allocation can commit.
    if event is None and now is not None:
        for e in capture.native_events(after):
            if "sharedAggregateSettlement" not in e or e in capture.native_events(current): continue
            settlement=validate_aggregate_settlement(e["sharedAggregateSettlement"])
            for tag,share in zip(settlement["meals"],settlement["allocation"]["shares"]):
                if not share["units"] or now>=tag["expiresAt"]: continue
                p=closing_particles.get(tag["shareId"])
                if (p is None or p["sharedMeal"]!=tag
                        or not math.isclose(float(p["amount"]),share["units"]/1000000.,rel_tol=0,abs_tol=1e-9)):
                    raise ValueError("aggregate initial reserved material missing or altered")


def share_identity(tag):
    """Same deterministic ID as the cooperative allocation contract.

    Legacy V1 tags remain limited to one directed share per request.
    A future multi-share tag must prove its complete native settlement;
    merely changing the recipient must never unlock another credit.
    """
    from .shared_v2_capsule import hash_value
    tag=valid(tag)
    if tag["version"]==2: return tag["shareId"]
    return hash_value({"domain":"cooperative-meal-share-v1","request":tag["request"],
                       "owner":tag["recipient"],"scope":tag["recipientScope"],"subject":tag["actor"]})


def project_history(groups,b,kind,receipt=None):
    """Project the existing signed resource journal by native capture ID."""
    tag=bind_offer(b)
    if tag is None: return
    share=share_identity(tag)
    group=groups.setdefault(history_key(tag),{"tag":tag,"shareId":share,"transfers":{},"receipts":{}})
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
        if old_tag is None or history_key(old_tag)!=history_key(tag): continue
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
    if tag["version"]==2:
        check_aggregate_journal(db,current,b,kind,pins,tag,auth)
        if not history_checked: check_history(db,b,kind,auth)
        return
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


def check_aggregate_journal(db,current,b,kind,pins,tag,auth):
    from . import shared_group_decision as decision, shared_contact as contact
    from . import shared_v2_capsule as cap,shared_v2_store as v2
    from .world_store import archived_lineage
    if kind=="resource_debit":
        aggregate=v2.existing(db,cap.hash_value({"domain":"cooperative-actions-journal-v1","request":tag["planRequest"]}),decision.COOPERATIVE_ACTIONS_KIND)
        if aggregate is None: raise ValueError("aggregate share missing committed actions")
        plan=decision.verify_actions_event(aggregate,auth)
        if any(aggregate["pins"].get(o)!=p.hex() for o,p in pins.items()): raise ValueError("aggregate share trust changed")
        proof=aggregate["actions"].get(tag["actor"])
        if proof is None: raise ValueError("aggregate share missing source action")
        uid=tag["victim"]
        row=current["life"]["lineage"].get(uid) or archived_lineage(db,uid,current,v2.head(db)[0])
        if not row or row.get("death_at") is None or row.get("death_cause")!="predation" or any(c["uuid"]==uid for c in current["world"]["creatures"]):
            raise ValueError("aggregate share requires committed native death")
        retained=validate_aggregate_settlement(row.get("sharedCaptureSettlement"))
        if retained["aggregate"]!=aggregate["id"] or tag not in retained["meals"] or retained["certifiedCapture"]["planDigest"]!=cap.hash_value(plan):
            raise ValueError("aggregate share retained settlement mismatch")
        units=next(s["units"] for s in retained["allocation"]["shares"] if s["shareId"]==tag["shareId"])
        if not units or b["mass"]>units/1000000+1e-9: raise ValueError("aggregate share exceeds allocation")
    else:
        old=contact.existing(db,"contact_attempt",tag["request"])
        if old is None: raise ValueError("aggregate credit missing local paid action")
        _,_,_,historical=contact.verify(old,auth)
        if historical!=pins: raise ValueError("aggregate credit action trust changed")
        proof=old["attempt"]
    d,o=contact.read_attempt(proof,pins)
    plan=decision.verify_action_offer(o,pins)
    if (o["version"]!=7 or o["id"]!=tag["request"] or plan["request"]!=tag["planRequest"]
            or not d["at"]<tag["expiresAt"]<=d["at"]+120.
            or cap.hash_value(d)!=tag["actionDigest"]
            or (o["source"],o["sourceScope"],o["target"],o["targetScope"],o["actor"],o["victim"])!=
               (tag["recipient"],tag["recipientScope"],tag["donor"],tag["donorScope"],tag["actor"],tag["victim"])):
        raise ValueError("aggregate share signed action binding")


def donor_share_status(units,roles,has_particle):
    """Only target-owner journal evidence establishes a settlement."""
    if type(units) is not int or units<0: raise ValueError("aggregate share units")
    if not units: return "no_allocation"
    if any("resource_settle" in r for r in roles): return "settled"
    if any("resource_debit" in r and "resource_refund" not in r for r in roles): return "in_transit"
    if any("resource_refund" in r for r in roles): return "refunded"
    return "reserved" if has_particle else "unavailable"


def donor_share_details(store,terminal,action,auth,pins):
    """Complete target-local share inventory, derived from the fenced head."""
    import json
    from . import shared_resource_archive as archive,shared_resource_journal as resource
    from . import shared_v2_store as v2,shared_capture_receipt as execution
    plan=action["plan"];uid=plan["target"]["subject"]
    remote=action["remote"];lead=next((r for r in remote if r["role"]=="lead"),remote[0])
    snapshot=store.load();data=snapshot["data"]
    if terminal["outcome"]!="killed":
        return [{"shareId":r["shareId"],"actor":r["subject"],"owner":r["owner"],
                 "units":0,"status":"no_allocation"} for r in remote]
    retained=execution.settlement_evidence(store.db,data,uid,
        {"request":plan["request"],"actor":lead["subject"],"target":uid},snapshot["snapshotId"])
    if retained is None or retained.get("version")!=2 or retained["aggregate"]!=action["id"]:
        raise ValueError("cooperative detail lacks native settlement")
    shares={r["shareId"]:int(r["units"]) for r in retained["allocation"]["shares"]}
    groups={};active=particles(data)
    for ident,kind,subject,raw,digest,_ in archive.logical_rows(store.db,v2.TABLE):
        if kind not in resource.KINDS: continue
        event=json.loads(raw)
        offered=event["debit"]["body"] if kind=="resource_cancel" else event["debit"]["body"]["offer"]["body"]
        tag=bind_offer(offered)
        if tag is None or tag["version"]!=2 or tag["shareId"] not in shares: continue
        if v2.sha(raw)!=digest: raise ValueError("cooperative detail resource digest")
        b,_,historical=resource.verify(event)
        resource.bind_owner(event,b,historical,auth)
        if any(pins.get(o)!=p for o,p in historical.items()):
            raise ValueError("cooperative detail resource pins")
        project_history(groups,b,kind,resource.capture_receipt(event,b))
    verify_history(groups)
    result=[]
    for tag in retained["meals"]:
        share=tag["shareId"];units=shares[share]
        roles=list(groups.get(share,{}).get("transfers",{}).values())
        result.append({"shareId":share,"actor":tag["actor"],"owner":tag["recipient"],
            "units":units,"status":donor_share_status(units,roles,share in active)})
    return result
