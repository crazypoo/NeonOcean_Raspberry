"""Independent-owner boundary contact: bounded nonlethal game encounters.

No ownership move, food credit, biomass debit, death or remote health
assignment. Each owner commits its exact local frame through the V2 journal.
An attempted strike costs energy even if the other animal escapes. Only a
committed attempt permits the receiving owner to evaluate its own outcome.
"""
import math
from copy import deepcopy
from . import shared_v2_capsule as cap, shared_contract as wire
from . import shared_runtime as runtime, shared_identity as keys
from . import shared_boundary_encounter as boundary, shared_territory_contact as territory, shared_capture_intent as capture, shared_group as group
from .shared_transfer_plan import hash_snapshot
from .scale_roster import UUID

KINDS=("contact_attempt","contact_result","contact_ack")
MAX_EVENTS=1024
TTL=45
CONTACT_TTL=20
# Expired attempts are not misses. Retire only the live recovery slot.
OFFLINE_RETENTION=86400
REACH=65.0
ENERGY_COST=5.0
FLOOR=45.0

def numeric(x,lo,hi):
    return type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi

def point(value):
    if not isinstance(value,list) or len(value)!=2 or not numeric(value[0],0,1280) or not numeric(value[1],0,720):
        raise ValueError("contact position")
    return value

def seam(source,target):
    # Same deterministic logical ordering as the managed topology.
    return "left" if source<target else "right"

def edge(p,side,source):
    return (p[0]>=1165 if (side=="left")==source else p[0]<=115)

def distance(a,b,side):
    return math.hypot(1280-a[0]+b[0] if side=="left" else a[0]+1280-b[0],a[1]-b[1])

def uid(x):
    return isinstance(x,str) and UUID.fullmatch(x) is not None

def compatible(data,purpose="pursuit"):
    e=data["ecology"]
    return (data["life"]["mode"]=="natural" and data["balance"]["boundaryMode"]=="open"
            and e.get("environment_enabled") is True and (purpose in ("school","territory","group") or e.get("predation_enabled") is True)
            and (purpose!="territory" or e.get("territory_enabled") is True)
            and (purpose not in ("capture","guard") or capture.enabled(data))
            and numeric(e.get("quality"),50,100) and numeric(e.get("oxygen"),45,100))

def resident(data,id,species,*,capture_target=False):
    row=boundary.resident(data,id)
    if (row["spec"]["id"]!=species or species in data["world"]["installed_specs"]
            or row.get("brooding") or row.get("partner_uuid")
            or not numeric(row.get("health"),0.001 if capture_target else FLOOR+1,100)
            or not numeric(row.get("energy"),0,100) or not numeric(row.get("stress"),0,100)
            or row.get("combat_recover_until",0)>data["ecology"]["clock"]):
        raise ValueError("contact resident unavailable")
    return row

def school_ready(data,row):
    e=data["ecology"]
    policy=row["spec"].get("social",{}).get("organization",{})
    return (row["spec"]["id"] in SCHOOL_SPECIES and row["spec"].get("school") is True
            and policy.get("groupStyle")!="family" and numeric(row.get("health"),55,100)
            and numeric(row.get("energy"),30,100) and numeric(row.get("satiety"),60,100)
            and row.get("action") in ("cruise","idle","follow") and not row.get("environment_risk")
            and not row.get("air_risk") and not row.get("sharedRendezvous")
            and row["uuid"] not in e.get("hunt_targets",{})
            and not (isinstance(row.get("sharedSchool"),dict) and row["sharedSchool"].get("until",0)>e["clock"]))


def actor_ready(data,row,kind):
    if kind=="territory": return territory.actor_ready(data,row)
    if kind in ("school","group"): return school_ready(data,row)
    e=data["ecology"]
    return (numeric(row.get("energy"),50,100) and numeric(row.get("health"),75,100)
            and row.get("action") in ("cruise","idle","pursuit","defend","intervene")
            and row.get("combat_strike_until",0)<=e["clock"]
            and row["uuid"] not in e.get("hunt_cooldown",{})
            and (kind not in ("pursuit","capture") or numeric(row.get("satiety"),0,79.999)))

def target_ready(data,row,kind,victim,actor_species=None):
    if kind in ("capture","guard"): return capture.target_ready(data,row,"orca" if kind=="guard" else actor_species)
    if kind=="territory": return row["spec"]["id"]==actor_species and territory.defender_site(data,row) is not None
    if kind in ("school","group"): return row["spec"]["id"]==actor_species and school_ready(data,row)
    if kind=="pursuit":
        species=row["spec"]["id"]
        if actor_species is None:
            return species=="seal" and row["spec"].get("shape")=="seal"
        shape="seal" if species in boundary.PURSUIT_PREY else "shark" if species in SHARKS else "turtle"
        return species in targets(kind,actor_species) and row["spec"].get("shape")==shape
    if row["spec"]["id"]!="orca" or data["ecology"].get("hunt_targets",{}).get(row["uuid"])!=victim:
        return False
    try:
        prey=boundary.resident(data,victim)
    except ValueError:
        return False
    return prey["spec"].get("shape") in ("seal","whale","humpback","sperm","pilot","shark")

def species_pair(kind):
    if kind=="pursuit": return "orca","seal"
    if kind=="defense": return "humpback_whale","orca"
    raise ValueError("contact purpose")

# Extended independent-owner contact remains nonlethal. Adult whale pack
# requirements and group defense stay with the native co-located engine.
SHARKS=frozenset(("shark","tiger_shark","greenland_shark"))
TURTLES=frozenset(("sea_turtle","green_sea_turtle","hawksbill_turtle"))
SCHOOL_SPECIES=frozenset(("neon_fish","pacific_sardine","atlantic_herring","atlantic_mackerel","indian_mackerel","arctic_cod","antarctic_silverfish","capelin"))

def targets(kind,actor):
    if kind=="capture" and actor=="orca": return boundary.PURSUIT_PREY
    if kind=="guard" and actor=="humpback_whale": return boundary.PURSUIT_PREY
    if kind=="territory" and actor in territory.SPECIES: return frozenset((actor,))
    if kind in ("school","group") and actor in SCHOOL_SPECIES: return frozenset((actor,))
    if kind=="pursuit" and actor=="orca":
        return boundary.PURSUIT_PREY|SHARKS|TURTLES
    if kind=="pursuit" and actor in SHARKS:
        return boundary.PURSUIT_PREY|TURTLES
    if kind=="defense" and actor=="humpback_whale":
        return frozenset(("orca",))
    return frozenset()

def offer_pair(b):
    if b["version"]==1:
        return species_pair(b["purpose"])
    if (b["version"]==3)!=(b["purpose"]=="school") or (b["version"]==4)!=(b["purpose"]=="territory") or (b["version"] in (5,7))!=(b["purpose"] in ("capture","guard")) or (b["purpose"]=="guard" and b["version"]!=7) or (b["version"]==6)!=(b["purpose"]=="group"): raise ValueError("contact purpose version")
    a,t=b["actorSpecies"],b["targetSpecies"]
    if not isinstance(a,str) or not isinstance(t,str) or t not in targets(b["purpose"],a):
        raise ValueError("contact species pair")
    return a,t

def catalog_pair(food,biome,kind,a,t):
    if kind=="guard": return a=="humpback_whale" and t in boundary.PURSUIT_PREY and a in food["regions"].get(biome,[]) and t in food["regions"].get(biome,[]) and "orca" in food.get("defense",{}).get(a,[])
    if kind=="territory": return a==t and a in territory.SPECIES and a in food["regions"].get(biome,[])
    if kind in ("school","group"): return a==t and a in SCHOOL_SPECIES and a in food["regions"].get(biome,[])
    return (a in food["regions"].get(biome,[]) and t in food["regions"].get(biome,[])
            and (food["feedingKind"].get(a)=="predation" and t in food["diet"].get(a,[])
                 if kind in ("pursuit","capture") else t in food.get("defense",{}).get(a,[])))

def read_offer(proof,pins):
    b=proof["body"]
    fields={"version","id","source","target","sourceScope","targetScope","targetActivation","descriptor",
            "actor","victim","purpose","protectedVictim","sourcePosition","targetPosition","issuedAt","expiresAt","nonce"}
    if b.get("version") in (2,3,4,5,6,7): fields|={"actorSpecies","targetSpecies"}
    if b.get("version")==7: fields.add("certificate")
    if b.get("version") in (3,6): fields.add("schoolDirection")
    if b.get("version")==6: fields.add("targetRank")
    if b.get("version")==4: fields.add("territorySite")
    if (set(b)!=fields or type(b["version"]) is not int or b["version"] not in (1,2,3,4,5,6,7)
            or not all(wire.hex64(b[k]) for k in ("id","source","target","sourceScope","targetScope","nonce"))
            or b["source"]==b["target"] or not uid(b["actor"]) or not uid(b["victim"]) or b["actor"]==b["victim"]
            or not numeric(b["issuedAt"],0,253402300799) or b["expiresAt"]!=b["issuedAt"]+TTL):
        raise ValueError("contact offer fields")
    if b["id"]!=cap.hash_value({"domain":"contact-offer-v1",**{k:v for k,v in b.items() if k!="id"}}): raise ValueError("contact offer id")
    offer_pair(b)
    if b["version"] in (3,6) and (type(b["schoolDirection"]) is not int or b["schoolDirection"] not in (-1,1)):
        raise ValueError("contact school direction")
    if b["version"]==6 and not numeric(b["targetRank"],0,210): raise ValueError("shared group target rank")
    if b["version"]==4 and not territory.valid_site_id(b["territorySite"]): raise ValueError("contact territory site")
    if b["purpose"]=="defense":
        if not uid(b["protectedVictim"]) or b["protectedVictim"] in (b["actor"],b["victim"]): raise ValueError("contact defended resident")
    elif b["protectedVictim"] is not None: raise ValueError("contact unexpected defended resident")
    side=seam(b["source"],b["target"])
    ap,bp=point(b["sourcePosition"]),point(b["targetPosition"])
    if not edge(ap,side,True) or not edge(bp,side,False) or distance(ap,bp,side)>REACH:
        raise ValueError("contact offer seam")
    cap.validate_activation(b["targetActivation"])
    from .shared_session import descriptor
    if descriptor(b["descriptor"])!=b["descriptor"] or b["descriptor"]["mode"]!="natural": raise ValueError("contact descriptor")
    verified=cap.verify("contact-offer-v1",proof,b["target"],pins)
    if b["version"]==7:
        from .shared_group_decision import verify_action_offer
        verify_action_offer(verified,pins)
    return verified

def local_descriptor(snapshot,repo,b,now):
    _,desc=runtime.project(snapshot,repo,now)
    if desc!=b["descriptor"] or not compatible(snapshot["data"],b["purpose"]): raise ValueError("contact local ecology")
    food=boundary.food_web(repo,snapshot["data"])
    a,t=offer_pair(b)
    if not catalog_pair(food,desc["biome"],b["purpose"],a,t): raise ValueError("contact catalog pair")

def make_offer(snapshot,repo,key,pins,auth,activation,source,source_scope,actor,purpose,position,nonce,now,*,actor_species=None,certificate=None):
    if actor_species is None:
        a,t=species_pair(purpose);allowed=frozenset((t,))
    else:
        a=actor_species;allowed=targets(purpose,a)
    if not allowed: raise ValueError("contact actor species")
    data=snapshot["data"]
    if not wire.hex64(source_scope) or not wire.hex64(nonce) or not uid(actor) or source==auth["owner"]: raise ValueError("contact proposal identity")
    side=seam(source,auth["owner"]);position=point(position)
    if not edge(position,side,True) or not compatible(data,purpose): return None
    _,desc=runtime.project(snapshot,repo,now)
    food=boundary.food_web(repo,data)
    plan=None
    if purpose=="guard" and certificate is None: raise ValueError("guard requires cooperative certificate")
    if certificate is not None:
        from .shared_group_decision import verify_plan_event,_fresh,defensive_members
        plan=verify_plan_event(certificate,auth,pins)
        _fresh(plan,now)
        if plan["kind"]!="hunt" or (purpose,actor_species) not in (("capture","orca"),("guard","humpback_whale")):
            raise ValueError("cooperative offer purpose")
        roster=defensive_members(plan) if purpose=="guard" else plan["members"]
        if not any(m["owner"]==source and m["scope"]==source_scope and m["subject"]==actor and m["species"]==actor_species for m in roster):
            raise ValueError("cooperative offer participant")
    options=[]
    for row in data["world"]["creatures"]:
        if plan is not None and row["uuid"]!=plan["target"]["subject"]: continue
        t=row["spec"]["id"]
        if t not in allowed or row["uuid"]==actor or not catalog_pair(food,desc["biome"],purpose,a,t): continue
        try:
            row=resident(data,row["uuid"],t,capture_target=purpose in ("capture","guard"));p=boundary.point(row["pos"])
            if not edge(p,side,False) or distance(position,p,side)>REACH: continue
            victim=data["ecology"].get("hunt_targets",{}).get(row["uuid"]) if purpose=="defense" else None
            if not target_ready(data,row,purpose,victim,actor_species): continue
            if purpose=="group" and not group.permits(row,actor,source,source_scope,now): continue
        except (ValueError,KeyError,TypeError): continue
        options.append((distance(position,p,side),row["uuid"],p,victim,t))
    if not options: return None
    _,target,pos,victim,t=min(options)
    b={"version":1,"source":source,"target":auth["owner"],"sourceScope":source_scope,"targetScope":auth["scope"],
       "targetActivation":activation,"descriptor":desc,"actor":actor,"victim":target,"purpose":purpose,"protectedVictim":victim,
       "sourcePosition":position,"targetPosition":pos,"issuedAt":now,"expiresAt":now+TTL,"nonce":nonce}
    if actor_species is not None:
        b.update(version=6 if purpose=="group" else 5 if purpose=="capture" else 4 if purpose=="territory" else 3 if purpose=="school" else 2,actorSpecies=a,targetSpecies=t)
    if purpose=="territory":
        chosen=next(row for row in data["world"]["creatures"] if row["uuid"]==target)
        b["territorySite"]=territory.defender_site(data,chosen)["id"]
    if purpose in ("school","group"):
        chosen=next(row for row in data["world"]["creatures"] if row["uuid"]==target)
        vy=chosen.get("vel",{}).get("$vec2",[0,0])[1]
        b["schoolDirection"]=1 if (pos[1]<100 or pos[1]<=620 and vy>=0) else -1
        if purpose=="group": b["targetRank"]=group.rank(chosen)
    if plan is not None:
        b.update(version=7,certificate=certificate)
    b["id"]=cap.hash_value({"domain":"contact-offer-v1",**b})
    local_descriptor(snapshot,repo,b,now)
    proof=cap.signed("contact-offer-v1",b,key)
    if plan is not None: read_offer(proof,pins)
    return proof

def school_hint(row,b,clock,expiry,source):
    # Same signed direction on either side. Only local steering, no graph edge.
    side=seam(b["source"],b["target"])
    row["sharedSchool"]={"version":1,"request":b["id"],"peer":b["victim"] if source else b["actor"],
                         "edge":"right" if (side=="left")==source else "left",
                         "direction":b["schoolDirection"],"until":float(clock)+10.0,"expiresAt":expiry}


def source_candidate(data,b,now):
    if not compatible(data,b["purpose"]) or not b["issuedAt"]<=now<b["expiresAt"]: raise ValueError("contact offer expired or disabled")
    row=resident(data,b["actor"],offer_pair(b)[0]);p=boundary.point(row["pos"])
    side=seam(b["source"],b["target"])
    if not actor_ready(data,row,b["purpose"]) or not edge(p,side,True) or distance(p,b["targetPosition"],side)>REACH:
        raise ValueError("contact actor moved or unavailable")
    if b["purpose"]=="group" and not group.permits(row,b["victim"],b["target"],b["targetScope"],now): raise ValueError("shared group already paired")
    after=deepcopy(data);after.pop("commitJournal",None)
    c=next(r for r in after["world"]["creatures"] if r["uuid"]==b["actor"])
    if b["purpose"]=="group":
        group.propose(after,c,b,now)
        after["world"].get("lifeSummaries",{}).pop(c["uuid"],None)
        return after,p
    if b["purpose"]=="school":
        school_hint(c,b,data["ecology"]["clock"],min(b["expiresAt"],now+CONTACT_TTL),True)
        after["world"].get("lifeSummaries",{}).pop(c["uuid"],None)
        return after,p
    if b["purpose"]=="territory":
        c["energy"]=float(c["energy"])-8.0
        after["territory"]["cooldowns"][c["uuid"]]=float(data["territory"]["clock"])+25.0
        after["world"].get("lifeSummaries",{}).pop(c["uuid"],None)
        return after,p
    c["energy"]=float(c["energy"])-ENERGY_COST
    c["combat_strike_until"]=float(data["ecology"]["clock"])+10.0
    if b["purpose"] in ("pursuit","capture"):
        after["ecology"]["hunt_cooldown"][c["uuid"]]=c["combat_strike_until"]
        for k in ("hunt_targets","pack_targets"):
            after["ecology"].get(k,{}).pop(c["uuid"],None)
    after["world"].get("lifeSummaries",{}).pop(c["uuid"],None)
    return after,p

def source_vital_receipt(before,after,offer):
    # Exact opening/closing projection for the foreground Native staging
    # check. The owner's signature attests the committed action, not a
    # remotely verifiable proof of execution in a particular binary.
    opening=next(r for r in before["world"]["creatures"] if r["uuid"]==offer["actor"])
    closing=next(r for r in after["world"]["creatures"] if r["uuid"]==offer["actor"])
    value={"health":opening["health"],"before":opening["energy"],"after":closing["energy"]}
    validate_source_vital(value)
    if closing["health"]!=opening["health"]: raise ValueError("source action changed health")
    return value

def validate_source_vital(value):
    if (not isinstance(value,dict) or set(value)!={"health","before","after"}
            or not numeric(value["health"],75,100) or not numeric(value["before"],50,100)
            or not numeric(value["after"],45,95) or value["after"]!=value["before"]-ENERGY_COST):
        raise ValueError("cooperative source vital payment")
    return value

def transition(head,before,after):
    return {"head":head,"before":hash_snapshot(before),"after":hash_snapshot(after)}

def check_transition(value):
    if (not isinstance(value,dict) or set(value)!={"head","before","after"} or type(value["head"]) is not int
            or not 1<=value["head"]<=2147483646 or not wire.hex64(value["before"]) or not wire.hex64(value["after"])):
        raise ValueError("contact transition")

def read_attempt(proof,pins):
    d=proof["body"];b=read_offer(d["offer"],pins)
    fields={"version","offer","position","at","transition"}
    if b["version"]==4: fields.add("territoryStrength")
    if b["version"] in (5,7): fields.add("guardPower" if b["purpose"]=="guard" else "strikePower")
    if b["version"]==6: fields.add("sourceRank")
    if b["version"]==7 and "sourceVital" in d:
        fields.add("sourceVital");validate_source_vital(d["sourceVital"])
    if (set(d)!=fields or type(d["version"]) is not int or d["version"]!=1
            or not numeric(d["at"],b["issuedAt"],b["expiresAt"]) or d["at"]>=b["expiresAt"]):
        raise ValueError("contact attempt fields")
    if b["version"]==6 and not numeric(d["sourceRank"],0,210): raise ValueError("shared group source rank")
    if b["purpose"]=="guard":
        if not numeric(d["guardPower"],.08,.30): raise ValueError("cooperative guard power")
    elif b["version"] in (5,7) and not numeric(d["strikePower"],8,16): raise ValueError("capture strike power")
    if b["version"]==4 and not numeric(d["territoryStrength"],0,150): raise ValueError("territory strength")
    check_transition(d["transition"])
    if d["transition"]["before"]==d["transition"]["after"]: raise ValueError("contact attempt must pay local energy")
    p=point(d["position"]);side=seam(b["source"],b["target"])
    if not edge(p,side,True) or distance(p,b["targetPosition"],side)>REACH: raise ValueError("contact attempt seam")
    return cap.verify("contact-attempt-v1",proof,b["source"],pins),b

def target_candidate(data,d,b,now,activation,*,db=None,pins=None):
    # A cooperative action cannot be resolved in the bilateral lane.
    if b["version"]==7: raise ValueError("cooperative action requires aggregate admission")
    # A stale or escaped target is a durable miss, never forced damage.
    if (not compatible(data,b["purpose"]) or activation!=b["targetActivation"] or not d["at"]<=now<min(b["expiresAt"],d["at"]+CONTACT_TTL)):
        return data,"miss"
    try:
        c=resident(data,b["victim"],offer_pair(b)[1],capture_target=b["purpose"]=="capture");p=boundary.point(c["pos"])
        side=seam(b["source"],b["target"])
        if not target_ready(data,c,b["purpose"],b["protectedVictim"],b.get("actorSpecies")) or not edge(p,side,False) or distance(d["position"],p,side)>REACH:
            return data,"miss"
    except (ValueError,KeyError,TypeError): return data,"miss"
    if b["purpose"]=="group" and not group.permits(c,b["actor"],b["source"],b["sourceScope"],now): return data,"miss"
    if b["purpose"]=="capture":
        binding=None
        if db is not None:
            from .shared_group_decision import capture_admission
            try: binding=capture_admission(db,data,d,b,pins,now)
            except ValueError: return data,"miss"
        return capture.admit(data,c,d,b,now,cooperative=binding)
    if b["purpose"]=="territory": return territory.resolve(data,c,d,b,now)
    result=deepcopy(data);result.pop("commitJournal",None)
    row=next(r for r in result["world"]["creatures"] if r["uuid"]==b["victim"])
    if b["purpose"]=="group":
        group.accept(result,row,b,d,now)
        result["world"].get("lifeSummaries",{}).pop(row["uuid"],None)
        return result,"hit"
    if b["purpose"]=="school":
        school_hint(row,b,data["ecology"]["clock"],min(b["expiresAt"],d["at"]+CONTACT_TTL),False)
        result["world"].get("lifeSummaries",{}).pop(row["uuid"],None)
        return result,"hit"
    # Explicit conservative nonlethal gameplay contact, no nutritional gain.
    # Never fake native lethal capture by setting health to zero.
    amount=6.0 if b["purpose"]=="pursuit" else 4.0
    if b.get("targetSpecies") in TURTLES: amount=3.0
    damage=min(amount,float(row["health"])-FLOOR)
    row["health"]=float(row["health"])-damage
    row["stress"]=min(100.0,float(row["stress"])+8.0)
    h=row.setdefault("health_history",{"damage":{},"burden":{},"recovery":0.0,"last":""})
    cause="predation" if b["purpose"]=="pursuit" else "combat"
    h["damage"][cause]=min(1e9,float(h["damage"].get(cause,0))+damage)
    h["burden"][cause]=min(100.0,float(h["burden"].get(cause,0))+damage);h["last"]=cause
    row["combat_recover_until"]=float(data["ecology"]["clock"])+10.0
    row["combat_retreat_pos"]={"$vec2":[min(1260.0,p[0]+220.0) if side=="left" else max(20.0,p[0]-220.0),p[1]]}
    if b["purpose"]=="defense":
        for k in ("hunt_targets","pack_targets"): result["ecology"].get(k,{}).pop(row["uuid"],None)
        result["ecology"]["hunt_cooldown"][row["uuid"]]=float(data["ecology"]["clock"])+10.0
    result["world"].get("lifeSummaries",{}).pop(row["uuid"],None)
    return result,"hit"

def read_result(proof,attempt,pins):
    d,b=read_attempt(attempt,pins);r=proof["body"]
    if b["version"]==7:
        from .shared_capture_receipt import verify_cooperative_terminal
        try: return verify_cooperative_terminal(proof,attempt,pins)
        except (ValueError,KeyError,TypeError) as exc:
            raise ValueError("cooperative action requires aggregate terminal receipt") from exc
    if (set(r)!={"version","attemptDigest","at","activation","outcome","transition"} or type(r["version"]) is not int or r["version"]!=1
            or r["attemptDigest"]!=cap.hash_value(attempt) or r["outcome"] not in ("hit","miss")
            or not numeric(r["at"],d["at"],253402300799)):
        raise ValueError("contact result binding")
    cap.validate_activation(r["activation"]);check_transition(r["transition"])
    if (r["transition"]["before"]==r["transition"]["after"])!=(r["outcome"]=="miss"): raise ValueError("contact result mutation binding")
    if r["outcome"]=="hit" and (r["activation"]!=b["targetActivation"] or r["at"]>=min(b["expiresAt"],d["at"]+CONTACT_TTL)):
        raise ValueError("contact late hit")
    return cap.verify("contact-result-v1",proof,b["target"],pins)

def event_id(kind,id):
    return cap.hash_value({"domain":"contact-journal-v1","kind":kind,"id":id})

def event(kind,attempt,result,pins):
    d,b=read_attempt(attempt,pins)
    id=event_id(kind,b["id"])
    value={"id":id,"kind":kind,"subject":"contact:"+id,"attempt":attempt,"result":result,
           "pins":{p:pins[p].hex() for p in (b["source"],b["target"])}}
    verify(value)
    return value

def verify(value,auth=None):
    fields={"id","kind","subject","attempt","result","pins"}
    if set(value) not in (fields,fields|{"counterReceipt"}) or value["kind"] not in KINDS: raise ValueError("contact journal fields")
    if "counterReceipt" in value and value["kind"]!="contact_ack": raise ValueError("counter source acknowledgement required")
    pins={p:bytes.fromhex(v) for p,v in value["pins"].items()}
    d,b=read_attempt(value["attempt"],pins)
    if set(pins)!={b["source"],b["target"]} or value["id"]!=event_id(value["kind"],b["id"]) or value["subject"]!="contact:"+value["id"]:
        raise ValueError("contact journal identity")
    r=None
    if value["kind"]=="contact_attempt":
        if value["result"] is not None: raise ValueError("contact attempt terminal")
    else:
        if b["version"]==7 and value["kind"]!="contact_ack": raise ValueError("cooperative terminal source acknowledgement only")
        r=read_result(value["result"],value["attempt"],pins)
    if "counterReceipt" in value:
        from .shared_capture_receipt import verify_counter_receipt
        verify_counter_receipt(value["counterReceipt"],value["attempt"],value["result"],pins)
    if auth is not None:
        role="target" if value["kind"]=="contact_result" else "source"
        if auth["owner"]!=b[role] or auth["scope"]!=b[role+"Scope"] or auth["public"]!=pins[auth["owner"]].hex():
            raise ValueError("contact journal local owner")
    return d,b,r,pins

def audit_record(value,auth,pins):
    """Authenticate retained contact evidence against caller-approved pins."""
    d,b,r,historical=verify(value,auth)
    if any(pins.get(peer)!=pub for peer,pub in historical.items()):
        raise ValueError("contact historical peer pin unavailable")
    return {"id":value["id"],"request":b["id"],"kind":value["kind"],
            "source":b["source"],"target":b["target"],"actor":b["actor"],
            "victim":b["victim"],"purpose":b["purpose"],
            "actorSpecies":offer_pair(b)[0],"targetSpecies":offer_pair(b)[1],
            "attemptAt":d["at"],"outcome":r["outcome"] if r is not None else None,
            "resultAt":r["at"] if r is not None else None}


def existing(db,kind,id):
    from . import shared_v2_store as v2
    return v2.existing(db,event_id(kind,id),kind)

def validate_event(db,current,after,value,repo):
    from . import shared_v2_store as v2, shared_resource_journal as resource
    d,b,r,pins=verify(value,resource.enrollment(db));kind=value["kind"]
    if existing(db,kind,b["id"]) is not None: raise ValueError("contact replay")
    if kind=="contact_ack":
        prior=existing(db,"contact_attempt",b["id"])
        if prior is None or prior["attempt"]!=value["attempt"]: raise ValueError("contact ack requires exact attempt")
        expected=group.acknowledge(current,b,d,r)
        if b["version"]==7:
            from .shared_capture_receipt import counter_authority,counter_candidate,counter_same_residency,verify_counter_receipt
            authority=counter_authority(value["attempt"],value["result"],pins)
            if authority is not None:
                receipt=verify_counter_receipt(value["counterReceipt"],value["attempt"],value["result"],pins)
                expected,body=counter_candidate(current,authority,receipt["at"],same_residency=counter_same_residency(db,value["attempt"],authority))
                if body!=receipt: raise ValueError("counter exact native candidate")
        if expected!=after: raise ValueError("contact ack exact candidate")
        from .shared_ledger_gate import require_inventory
        require_inventory(current);require_inventory(after)
        return
    if kind=="contact_attempt":
        if b["version"]==7:
            from .shared_group_decision import validate_action_source
            validate_action_source(db,current,b,pins,d["at"])
        expected,p=source_candidate(current,b,d["at"])
        if b["version"]==7 and d.get("sourceVital")!=source_vital_receipt(current,expected,b):
            raise ValueError("cooperative source native payment required")
        if p!=d["position"]: raise ValueError("contact position binding")
        if b["version"]==6 and d["sourceRank"]!=group.rank(resident(current,b["actor"],offer_pair(b)[0])): raise ValueError("shared group exact source rank")
        if b["purpose"]=="guard":
            if d["guardPower"]!=capture.guard_power(resident(current,b["actor"],offer_pair(b)[0])):
                raise ValueError("cooperative exact guard power binding")
        elif b["version"] in (5,7) and d["strikePower"]!=capture.strike_power(resident(current,b["actor"],offer_pair(b)[0])):
            raise ValueError("capture exact source power binding")
        if b["version"]==4 and d["territoryStrength"]!=territory.strength(resident(current,b["actor"],offer_pair(b)[0]),False):
            raise ValueError("territory strength exact source binding")
        tr=d["transition"]
    else:
        expected,outcome=target_candidate(current,d,b,r["at"],r["activation"],db=db,pins=pins)
        if outcome!=r["outcome"]: raise ValueError("contact outcome binding")
        tr=r["transition"]
    if tr!=transition(v2.head(db)[0],current,after) or expected!=after: raise ValueError("contact exact local candidate")
    from .shared_ledger_gate import require_inventory
    require_inventory(current);require_inventory(after)

def project(groups,value,id,kind,subject):
    # Fast digest-only journal projection; the caller has already checked
    # canonical raw bytes and checkpoint identity. Full audits verify proof.
    if set(value) not in ({"id","kind","subject","attempt","result","pins"},{"id","kind","subject","attempt","result","pins","counterReceipt"}) or (value["id"],value["kind"],value["subject"])!=(id,kind,subject):
        raise ValueError("contact journal projection")
    request=value["attempt"]["body"]["offer"]["body"]["id"]
    if not wire.hex64(request) or id!=event_id(kind,request) or subject!="contact:"+id:
        raise ValueError("contact journal request binding")
    group=groups.setdefault(request,{})
    if kind in group: raise ValueError("contact duplicate journal role")
    group[kind]=(cap.hash_value(value["attempt"]),cap.hash_value(value["pins"]))
    return request


def verify_groups(groups,*,closed=False,allow_expired=False):
    for group in groups.values():
        roles=set(group)
        allowed=({"contact_attempt","contact_ack"},{"contact_result"})
        if roles not in allowed and (roles!={"contact_attempt"} or closed and not allow_expired):
            raise ValueError("contact journal role chain")
        if len(set(group.values()))!=1: raise ValueError("contact journal exact attempt chain")


def cooperative_action_deadline(d,b):
    """End of admission, not a claim that the target missed.

    Keep the signed paid action in retained history for subsequent proof
    verification and resource credits; only release the live action slot.
    """
    if b["version"]!=7: raise ValueError("cooperative action required")
    return min(b["expiresAt"],d["at"]+CONTACT_TTL,b["certificate"]["plan"]["expiresAt"])


def unresolved(db,remote=None,*,cooperative=True):
    from . import shared_v2_store as v2
    for raw,digest in db.execute("SELECT payload,digest FROM "+v2.TABLE+" WHERE kind='contact_attempt' ORDER BY id"):
        import json
        if v2.sha(raw)!=digest: raise ValueError("contact pending integrity")
        value=json.loads(raw);d,b,_,_=verify(value)
        if (cooperative or b["version"]!=7) and (remote is None or b["target"]==remote) and existing(db,"contact_ack",b["id"]) is None:
            yield value


def cold_attempt(db,id):
    from . import shared_resource_archive as archive
    return archive.present(db,archive.CONTACT_TABLE) and db.execute(
        "SELECT 1 FROM "+archive.CONTACT_TABLE+" WHERE id=? AND kind='contact_attempt'",
        (event_id("contact_attempt",id),)).fetchone() is not None


def cold_page(db,remote,after="",limit=32,*,cooperative=True):
    """Bounded scan of retired attempts, for receipt-only recovery."""
    import json
    from . import shared_resource_archive as archive, shared_v2_store as v2
    if not archive.present(db,archive.CONTACT_TABLE): return None,""
    rows=db.execute("SELECT id,payload,digest FROM "+archive.CONTACT_TABLE+
        " WHERE kind='contact_attempt' AND id>? ORDER BY id LIMIT ?",(after,limit)).fetchall()
    for id,packed,digest in rows:
        raw=archive.unpack(packed)
        if v2.sha(raw)!=digest: raise ValueError("contact cold pending integrity")
        value=json.loads(raw);d,b,_,_=verify(value)
        if (cooperative or b["version"]!=7) and b["target"]==remote and existing(db,"contact_ack",b["id"]) is None:
            return value,id
    return None,rows[-1][0] if len(rows)==limit else ""


def capacity(db,kind,request_id=None):
    from . import shared_v2_store as v2
    counts=dict(db.execute("SELECT kind,COUNT(*) FROM "+v2.TABLE+" WHERE kind IN (?,?,?) GROUP BY kind",KINDS))
    # ACKs can arrive after their original attempt was archived. Count
    # only unresolved active attempts rather than subtracting all ACKs.
    pending=sum(1 for _ in unresolved(db))
    delta=1 if kind=="contact_attempt" else -1 if kind=="contact_ack" and request_id is not None and not cold_attempt(db,request_id) else 0
    if pending+delta<0 or pending+delta>32 or sum(counts.values())+1+pending+delta>MAX_EVENTS:
        raise ValueError("contact retained journal capacity")

def prepare(store,request,key,pins,repo,auth,now,activation):
    current=store.load();data=current["data"];kind=request["kind"]
    fields={"kind","offer"} if kind=="contact_attempt" else {"kind","attempt","result"} if kind=="contact_ack" else {"kind","attempt"}
    if set(request)!=fields: raise ValueError("contact frame request")
    if kind=="contact_attempt":
        offered=request["offer"];b=read_offer(offered,pins)
        prior=existing(store.db,kind,b["id"])
        if prior is not None:
            if prior["attempt"]["body"]["offer"]!=offered: raise ValueError("contact attempt conflict")
            verify(prior,auth);return None,prior
        if auth["owner"]!=b["source"] or auth["scope"]!=b["sourceScope"]: raise ValueError("contact source scope")
        for pending in unresolved(store.db):
            old,previous,_,_=verify(pending,auth)
            if previous["version"]==7 and now>=cooperative_action_deadline(old,previous):
                # Expired admission cannot block unrelated live actions.
                # Full retained-history validation still forbids paying
                # twice for the same cooperative plan and participant.
                continue
            same_bundle=(b["version"]==7 and previous["version"]==7 and
                         b["certificate"]==previous["certificate"] and b["actor"]!=previous["actor"])
            if (previous["target"]==b["target"] and not same_bundle) or (previous["actor"]==b["actor"] and now<min(previous["expiresAt"],old["at"]+CONTACT_TTL)):
                raise ValueError("contact actor or peer already pending")
        if b["version"]==7:
            from .shared_group_decision import validate_action_source
            validate_action_source(store.db,data,b,pins,now)
        local_descriptor(current,repo,b,now)
        after,p=source_candidate(data,b,now)
        body={"version":1,"offer":offered,"position":p,"at":now,"transition":transition(current["snapshotId"],data,after)}
        if b["version"]==7: body["sourceVital"]=source_vital_receipt(data,after,b)
        if b["version"]==6: body["sourceRank"]=group.rank(resident(data,b["actor"],offer_pair(b)[0]))
        if b["purpose"]=="guard": body["guardPower"]=capture.guard_power(resident(data,b["actor"],offer_pair(b)[0]))
        elif b["version"] in (5,7): body["strikePower"]=capture.strike_power(resident(data,b["actor"],offer_pair(b)[0]))
        if b["version"]==4: body["territoryStrength"]=territory.strength(resident(data,b["actor"],offer_pair(b)[0]),False)
        attempt=cap.signed("contact-attempt-v1",body,key)
        value=event(kind,attempt,None,pins)
    else:
        attempt=request["attempt"];d,b=read_attempt(attempt,pins)
        prior=existing(store.db,kind,b["id"])
        if prior is not None:
            if prior["attempt"]!=attempt or kind=="contact_ack" and prior["result"]!=request["result"]: raise ValueError("contact terminal conflict")
            verify(prior,auth);return None,prior
        if kind=="contact_ack":
            value=event(kind,attempt,request["result"],pins)
            after=group.acknowledge(data,b,d,read_result(request["result"],attempt,pins))
            if b["version"]==7:
                from .shared_capture_receipt import counter_authority,counter_candidate,counter_same_residency,COUNTER_DOMAIN
                authority=counter_authority(attempt,request["result"],pins)
                if authority is not None:
                    after,body=counter_candidate(data,authority,now,same_residency=counter_same_residency(store.db,attempt,authority))
                    value["counterReceipt"]=cap.signed(COUNTER_DOMAIN,body,key)
        else:
            if auth["owner"]!=b["target"] or auth["scope"]!=b["targetScope"]: raise ValueError("contact target scope")
            if now<d["at"]: raise ValueError("contact clock skew")
            after,outcome=target_candidate(data,d,b,now,activation,db=store.db,pins=pins)
            if outcome=="hit": local_descriptor(current,repo,b,now)
            body={"version":1,"attemptDigest":cap.hash_value(attempt),"at":now,"activation":activation,
                  "outcome":outcome,"transition":transition(current["snapshotId"],data,after)}
            value=event(kind,attempt,cap.signed("contact-result-v1",body,key),pins)
    capacity(store.db,kind,b["id"])
    validate_event(store.db,data,after,value,repo)
    return after,value
