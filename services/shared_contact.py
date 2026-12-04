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
from . import shared_boundary_encounter as boundary
from .shared_transfer_plan import hash_snapshot
from .scale_roster import UUID

KINDS=("contact_attempt","contact_result","contact_ack")
MAX_EVENTS=1024
TTL=45
CONTACT_TTL=20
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

def compatible(data):
    e=data["ecology"]
    return (data["life"]["mode"]=="natural" and data["balance"]["boundaryMode"]=="open"
            and e.get("environment_enabled") is True and e.get("predation_enabled") is True
            and numeric(e.get("quality"),50,100) and numeric(e.get("oxygen"),45,100))

def resident(data,id,species):
    row=boundary.resident(data,id)
    if (row["spec"]["id"]!=species or species in data["world"]["installed_specs"]
            or row.get("brooding") or row.get("partner_uuid")
            or not numeric(row.get("health"),FLOOR+1,100)
            or not numeric(row.get("energy"),0,100) or not numeric(row.get("stress"),0,100)
            or row.get("combat_recover_until",0)>data["ecology"]["clock"]):
        raise ValueError("contact resident unavailable")
    return row

def actor_ready(data,row,kind):
    e=data["ecology"]
    return (numeric(row.get("energy"),50,100) and numeric(row.get("health"),75,100)
            and row.get("action") in ("cruise","idle","pursuit","defend","intervene")
            and row.get("combat_strike_until",0)<=e["clock"]
            and row["uuid"] not in e.get("hunt_cooldown",{})
            and (kind!="pursuit" or numeric(row.get("satiety"),0,79.999)))

def target_ready(data,row,kind,victim):
    if kind=="pursuit":
        return row["spec"]["id"]=="seal" and row["spec"].get("shape")=="seal"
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

def read_offer(proof,pins):
    b=proof["body"]
    fields={"version","id","source","target","sourceScope","targetScope","targetActivation","descriptor",
            "actor","victim","purpose","protectedVictim","sourcePosition","targetPosition","issuedAt","expiresAt","nonce"}
    if (set(b)!=fields or type(b["version"]) is not int or b["version"]!=1
            or not all(wire.hex64(b[k]) for k in ("id","source","target","sourceScope","targetScope","nonce"))
            or b["source"]==b["target"] or not uid(b["actor"]) or not uid(b["victim"]) or b["actor"]==b["victim"]
            or not numeric(b["issuedAt"],0,253402300799) or b["expiresAt"]!=b["issuedAt"]+TTL):
        raise ValueError("contact offer fields")
    if b["id"]!=cap.hash_value({"domain":"contact-offer-v1",**{k:v for k,v in b.items() if k!="id"}}): raise ValueError("contact offer id")
    species_pair(b["purpose"])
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
    return cap.verify("contact-offer-v1",proof,b["target"],pins)

def local_descriptor(snapshot,repo,b,now):
    _,desc=runtime.project(snapshot,repo,now)
    if desc!=b["descriptor"] or not compatible(snapshot["data"]): raise ValueError("contact local ecology")
    food=boundary.food_web(repo,snapshot["data"])
    a,t=species_pair(b["purpose"])
    if any(x not in food["regions"].get(desc["biome"],[]) for x in (a,t)): raise ValueError("contact habitat")
    if b["purpose"]=="pursuit" and (food["feedingKind"].get(a)!="predation" or t not in food["diet"].get(a,[])): raise ValueError("contact diet")
    if b["purpose"]=="defense" and t not in food.get("defense",{}).get(a,[]): raise ValueError("contact defense catalog")

def make_offer(snapshot,repo,key,pins,auth,activation,source,source_scope,actor,purpose,position,nonce,now):
    a,t=species_pair(purpose)
    data=snapshot["data"]
    if not wire.hex64(source_scope) or not wire.hex64(nonce) or not uid(actor) or source==auth["owner"]: raise ValueError("contact proposal identity")
    side=seam(source,auth["owner"]);position=point(position)
    if not edge(position,side,True) or not compatible(data): return None
    _,desc=runtime.project(snapshot,repo,now)
    options=[]
    for row in data["world"]["creatures"]:
        if row["spec"]["id"]!=t or row["uuid"]==actor: continue
        try:
            row=resident(data,row["uuid"],t);p=boundary.point(row["pos"])
            if not edge(p,side,False) or distance(position,p,side)>REACH: continue
            victim=data["ecology"].get("hunt_targets",{}).get(row["uuid"]) if purpose=="defense" else None
            if not target_ready(data,row,purpose,victim): continue
        except (ValueError,KeyError,TypeError): continue
        options.append((distance(position,p,side),row["uuid"],p,victim))
    if not options: return None
    _,target,pos,victim=min(options)
    b={"version":1,"source":source,"target":auth["owner"],"sourceScope":source_scope,"targetScope":auth["scope"],
       "targetActivation":activation,"descriptor":desc,"actor":actor,"victim":target,"purpose":purpose,"protectedVictim":victim,
       "sourcePosition":position,"targetPosition":pos,"issuedAt":now,"expiresAt":now+TTL,"nonce":nonce}
    b["id"]=cap.hash_value({"domain":"contact-offer-v1",**b})
    local_descriptor(snapshot,repo,b,now)
    return cap.signed("contact-offer-v1",b,key)

def source_candidate(data,b,now):
    if not compatible(data) or not b["issuedAt"]<=now<b["expiresAt"]: raise ValueError("contact offer expired or disabled")
    row=resident(data,b["actor"],species_pair(b["purpose"])[0]);p=boundary.point(row["pos"])
    side=seam(b["source"],b["target"])
    if not actor_ready(data,row,b["purpose"]) or not edge(p,side,True) or distance(p,b["targetPosition"],side)>REACH:
        raise ValueError("contact actor moved or unavailable")
    after=deepcopy(data);after.pop("commitJournal",None)
    c=next(r for r in after["world"]["creatures"] if r["uuid"]==b["actor"])
    c["energy"]=float(c["energy"])-ENERGY_COST
    c["combat_strike_until"]=float(data["ecology"]["clock"])+10.0
    if b["purpose"]=="pursuit":
        after["ecology"]["hunt_cooldown"][c["uuid"]]=c["combat_strike_until"]
        for k in ("hunt_targets","pack_targets"):
            after["ecology"].get(k,{}).pop(c["uuid"],None)
    after["world"].get("lifeSummaries",{}).pop(c["uuid"],None)
    return after,p

def transition(head,before,after):
    return {"head":head,"before":hash_snapshot(before),"after":hash_snapshot(after)}

def check_transition(value):
    if (not isinstance(value,dict) or set(value)!={"head","before","after"} or type(value["head"]) is not int
            or not 1<=value["head"]<=2147483646 or not wire.hex64(value["before"]) or not wire.hex64(value["after"])):
        raise ValueError("contact transition")

def read_attempt(proof,pins):
    d=proof["body"];b=read_offer(d["offer"],pins)
    if (set(d)!={"version","offer","position","at","transition"} or type(d["version"]) is not int or d["version"]!=1
            or not numeric(d["at"],b["issuedAt"],b["expiresAt"]) or d["at"]>=b["expiresAt"]):
        raise ValueError("contact attempt fields")
    check_transition(d["transition"])
    if d["transition"]["before"]==d["transition"]["after"]: raise ValueError("contact attempt must pay local energy")
    p=point(d["position"]);side=seam(b["source"],b["target"])
    if not edge(p,side,True) or distance(p,b["targetPosition"],side)>REACH: raise ValueError("contact attempt seam")
    return cap.verify("contact-attempt-v1",proof,b["source"],pins),b

def target_candidate(data,d,b,now,activation):
    # A stale or escaped target is a durable miss, never forced damage.
    if (not compatible(data) or activation!=b["targetActivation"] or not d["at"]<=now<min(b["expiresAt"],d["at"]+CONTACT_TTL)):
        return data,"miss"
    try:
        c=resident(data,b["victim"],species_pair(b["purpose"])[1]);p=boundary.point(c["pos"])
        side=seam(b["source"],b["target"])
        if not target_ready(data,c,b["purpose"],b["protectedVictim"]) or not edge(p,side,False) or distance(d["position"],p,side)>REACH:
            return data,"miss"
    except (ValueError,KeyError,TypeError): return data,"miss"
    result=deepcopy(data);result.pop("commitJournal",None)
    row=next(r for r in result["world"]["creatures"] if r["uuid"]==b["victim"])
    # Explicit conservative nonlethal gameplay contact, no nutritional gain.
    # Never fake native lethal capture by setting health to zero.
    damage=min(6.0 if b["purpose"]=="pursuit" else 4.0,float(row["health"])-FLOOR)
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
    if set(value)!={"id","kind","subject","attempt","result","pins"} or value["kind"] not in KINDS: raise ValueError("contact journal fields")
    pins={p:bytes.fromhex(v) for p,v in value["pins"].items()}
    d,b=read_attempt(value["attempt"],pins)
    if set(pins)!={b["source"],b["target"]} or value["id"]!=event_id(value["kind"],b["id"]) or value["subject"]!="contact:"+value["id"]:
        raise ValueError("contact journal identity")
    r=None
    if value["kind"]=="contact_attempt":
        if value["result"] is not None: raise ValueError("contact attempt terminal")
    else: r=read_result(value["result"],value["attempt"],pins)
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
        if prior is None or prior["attempt"]!=value["attempt"] or current!=after: raise ValueError("contact ack requires exact attempt")
        return
    if kind=="contact_attempt":
        expected,p=source_candidate(current,b,d["at"])
        if p!=d["position"]: raise ValueError("contact position binding")
        tr=d["transition"]
    else:
        expected,outcome=target_candidate(current,d,b,r["at"],r["activation"])
        if outcome!=r["outcome"]: raise ValueError("contact outcome binding")
        tr=r["transition"]
    if tr!=transition(v2.head(db)[0],current,after) or expected!=after: raise ValueError("contact exact local candidate")
    from .shared_ledger_gate import require_inventory
    require_inventory(current);require_inventory(after)

def project(groups,value,id,kind,subject):
    # Fast digest-only journal projection; the caller has already checked
    # canonical raw bytes and checkpoint identity. Full audits verify proof.
    if set(value)!={"id","kind","subject","attempt","result","pins"} or (value["id"],value["kind"],value["subject"])!=(id,kind,subject):
        raise ValueError("contact journal projection")
    request=value["attempt"]["body"]["offer"]["body"]["id"]
    if not wire.hex64(request) or id!=event_id(kind,request) or subject!="contact:"+id:
        raise ValueError("contact journal request binding")
    group=groups.setdefault(request,{})
    if kind in group: raise ValueError("contact duplicate journal role")
    group[kind]=(cap.hash_value(value["attempt"]),cap.hash_value(value["pins"]))
    return request


def verify_groups(groups,*,closed=False):
    for group in groups.values():
        roles=set(group)
        allowed=({"contact_attempt","contact_ack"},{"contact_result"})
        if roles not in allowed and (closed or roles!={"contact_attempt"}):
            raise ValueError("contact journal role chain")
        if len(set(group.values()))!=1: raise ValueError("contact journal exact attempt chain")


def unresolved(db,remote=None):
    from . import shared_v2_store as v2
    for raw,digest in db.execute("SELECT payload,digest FROM "+v2.TABLE+" WHERE kind='contact_attempt' ORDER BY id"):
        import json
        if v2.sha(raw)!=digest: raise ValueError("contact pending integrity")
        value=json.loads(raw);d,b,_,_=verify(value)
        if (remote is None or b["target"]==remote) and existing(db,"contact_ack",b["id"]) is None:
            yield value


def capacity(db,kind):
    from . import shared_v2_store as v2
    counts=dict(db.execute("SELECT kind,COUNT(*) FROM "+v2.TABLE+" WHERE kind IN (?,?,?) GROUP BY kind",KINDS))
    pending=counts.get("contact_attempt",0)-counts.get("contact_ack",0)
    delta=1 if kind=="contact_attempt" else -1 if kind=="contact_ack" else 0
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
            if previous["target"]==b["target"] or (previous["actor"]==b["actor"] and now<min(previous["expiresAt"],old["at"]+CONTACT_TTL)):
                raise ValueError("contact actor or peer already pending")
        local_descriptor(current,repo,b,now)
        after,p=source_candidate(data,b,now)
        body={"version":1,"offer":offered,"position":p,"at":now,"transition":transition(current["snapshotId"],data,after)}
        attempt=cap.signed("contact-attempt-v1",body,key)
        value=event(kind,attempt,None,pins)
    else:
        attempt=request["attempt"];d,b=read_attempt(attempt,pins)
        prior=existing(store.db,kind,b["id"])
        if prior is not None:
            if prior["attempt"]!=attempt or kind=="contact_ack" and prior["result"]!=request["result"]: raise ValueError("contact terminal conflict")
            verify(prior,auth);return None,prior
        if kind=="contact_ack":
            value=event(kind,attempt,request["result"],pins);after=data
        else:
            if auth["owner"]!=b["target"] or auth["scope"]!=b["targetScope"]: raise ValueError("contact target scope")
            if now<d["at"]: raise ValueError("contact clock skew")
            after,outcome=target_candidate(data,d,b,now,activation)
            if outcome=="hit": local_descriptor(current,repo,b,now)
            body={"version":1,"attemptDigest":cap.hash_value(attempt),"at":now,"activation":activation,
                  "outcome":outcome,"transition":transition(current["snapshotId"],data,after)}
            value=event(kind,attempt,cap.signed("contact-result-v1",body,key),pins)
    capacity(store.db,kind)
    validate_event(store.db,data,after,value,repo)
    return after,value
