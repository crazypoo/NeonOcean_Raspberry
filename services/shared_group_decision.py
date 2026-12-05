"""All-current-owner endorsement of a reciprocal school view.

Endorsements are durable, one per wall-clock window per device, and only
confirm an exact observed decision digest. They cannot grant a write,
migration, strike, resource credit or independent topology authority.
"""
from pathlib import Path
from . import shared_v2_capsule as cap, shared_contract as wire
from . import shared_contact as contact, shared_identity as keys
from . import shared_settlement as settlement, shared_term_journal as journal
from . import shared_transaction as tx

DOMAIN="shared-group-decision-v1"
WINDOW=60
NAME="ecology-group-last-endorsement-v1.json"

def candidate(view,round_value,now):
    if not view["complete"] or not view["consistent"] or not view["components"]: return None
    slot=int(now//WINDOW)
    expires=min((slot+1)*WINDOW,view["edgeExpiresAt"])
    if expires<=now: return None
    return {"version":1,"round":round_value,"slot":slot,"expiresAt":expires,
            "digest":cap.hash_value({"round":round_value,"components":view["components"],"edges":view["edgeDigest"]})}

def read_vote(proof,owner,pins,round_value,now=None):
    body=cap.verify(DOMAIN,proof,owner,pins)
    if not isinstance(body,dict) or set(body)!={"version","owner","decision"} or type(body["version"]) is not int or body["version"]!=1 or body["owner"]!=owner:
        raise ValueError("shared group endorsement owner")
    value=body["decision"]
    if (not isinstance(value,dict) or set(value)!={"version","round","slot","expiresAt","digest"}
            or type(value["version"]) is not int or value["version"]!=1
            or value["round"]!=round_value or owner not in round_value["members"]
            or type(value["slot"]) is not int or value["slot"]<0
            or not contact.numeric(value["expiresAt"],value["slot"]*WINDOW,(value["slot"]+1)*WINDOW)
            or not wire.hex64(value["digest"])):
        raise ValueError("shared group endorsement decision")
    if now is not None and (value["slot"]!=int(now//WINDOW) or now>=value["expiresAt"]):
        raise ValueError("shared group endorsement expired")
    return body

def issue(key,pins,value,now):
    if value is None: return None
    owner=wire.identity(keys.public_key(key))
    root=keys.private_dir(Path(key).parent)
    proof=cap.signed(DOMAIN,{"version":1,"owner":owner,"decision":value},key)
    read_vote(proof,owner,pins,value["round"],now)
    # Same lock as topology votes; never overwrite a conflicting retained
    # endorsement during the same window, even after process restart.
    from .shared_independent_release import atomic_private
    with journal.admission(root) as held:
        if not held: return None
        try: old=settlement.private_read(root/NAME)
        except FileNotFoundError: old=None
        if old is not None:
            prior=old["body"]["decision"]
            read_vote(old,owner,pins,prior["round"])
            if prior["slot"]>value["slot"]: return None
            if prior["slot"]==value["slot"]: return old if prior==value else None
        atomic_private(root/NAME,tx.canonical(proof))
        return proof

def matching_voters(value,votes):
    if value is None: return []
    return sorted(o for o,p in votes.items() if o in value["round"]["members"]
                  and p["body"]["owner"]==o and p["body"]["decision"]==value)

def verify_certificate(value,votes,pins,now):
    if value is None or set(votes)!=set(value["round"]["members"]):
        raise ValueError("shared group endorsement certificate incomplete")
    for owner,proof in votes.items():
        body=read_vote(proof,owner,pins,value["round"],now)
        if body["decision"]!=value: raise ValueError("shared group endorsement certificate mismatch")
    return {"decision":value,"votes":votes,"writes":False}

# Multi-owner encounter certificates share the existing V2 snapshot journal.
# They are retained evidence only: no steering, strike, reservation, escrow,
# or native execution is authorized by a cooperative_plan record.
COOPERATIVE_KIND="cooperative_plan"
COOPERATIVE_DOMAIN="shared-cooperative-owner-approval-v1"
COOPERATIVE_LIMIT=256
COOPERATIVE_ROLES={"hunt":("lead","pursue","block"),"defense":("lead","guard","intercept")}
COOPERATIVE_TTL=20


def _integer(value,low=0,high=2**53-1):
    return type(value) is int and low<=value<=high


def _subject(row,*,participant=False):
    fields={"owner","scope","subject","species"}|({"role"} if participant else set())
    if (not isinstance(row,dict) or set(row)!=fields
            or not wire.hex64(row["owner"]) or not wire.hex64(row["scope"])
            or not contact.uid(row["subject"]) or not isinstance(row["species"],str)
            or not 1<=len(row["species"])<=64):
        raise ValueError("cooperative subject identity")
    return row["owner"],row["scope"],row["subject"]


def defensive_members(plan):
    return plan["defense"]["members"] if plan.get("version")==2 else []


def participants(plan):
    return [*plan["members"],*defensive_members(plan)]


def validate_plan(plan):
    fields={"version","kind","round","request","target","members","issuedAt","expiresAt"}
    if isinstance(plan,dict) and plan.get("version")==2: fields.add("defense")
    if (not isinstance(plan,dict) or set(plan)!=fields or not _integer(plan["version"],1,2)
            or not isinstance(plan["kind"],str) or plan["kind"] not in COOPERATIVE_ROLES
            or not wire.hex64(plan["request"]) or not _integer(plan["issuedAt"])
            or not _integer(plan["expiresAt"]) or not 0<plan["expiresAt"]-plan["issuedAt"]<=COOPERATIVE_TTL):
        raise ValueError("cooperative plan shape")
    round_value=plan["round"]
    if (not isinstance(round_value,dict) or set(round_value)!={"digest","term","membershipEpoch","members"}
            or not wire.hex64(round_value["digest"]) or not wire.hex64(round_value["membershipEpoch"])
            or not _integer(round_value["term"],1) or not isinstance(round_value["members"],list)
            or not 2<=len(round_value["members"])<=wire.MAX_PEERS+1
            or not all(wire.hex64(o) for o in round_value["members"])
            or round_value["members"]!=sorted(set(round_value["members"]))):
        raise ValueError("cooperative topology identity")
    target=_subject(plan["target"])
    members=plan["members"]
    if not isinstance(members,list) or not 2<=len(members)<=16:
        raise ValueError("cooperative member budget")
    ids=[_subject(m,participant=True) for m in members]
    if ids!=sorted(ids) or len({r[2] for r in ids+[target]})!=len(ids)+1:
        raise ValueError("cooperative duplicate or noncanonical member")
    if (any(m["role"] not in COOPERATIVE_ROLES[plan["kind"]] for m in members)
            or sum(m["role"]=="lead" for m in members)!=1
            or len({r[0] for r in ids})<2):
        raise ValueError("cooperative roles")
    defense_ids=[]
    if plan["version"]==2:
        defense=plan["defense"]
        if (plan["kind"]!="hunt" or not isinstance(defense,dict) or set(defense)!={"protected","threat","members"}
                or defense["protected"]!=plan["target"]["subject"]
                or defense["threat"] not in {m["subject"] for m in members}
                or not isinstance(defense["members"],list) or not 1<=len(defense["members"])<=3
                or len(members)+len(defense["members"])>16):
            raise ValueError("cooperative defense threat and protected target")
        defense_ids=[_subject(m,participant=True) for m in defense["members"]]
        if (defense_ids!=sorted(defense_ids) or len({r[2] for r in ids+defense_ids+[target]})!=len(ids)+len(defense_ids)+1
                or any(m["species"]!="humpback_whale" or m["role"] not in ("guard","intercept")
                       or m["owner"]==target[0] for m in defense["members"])):
            raise ValueError("cooperative defense remote roster")
    scopes={}
    for owner,scope,_ in ids+defense_ids+[target]:
        if owner not in round_value["members"] or scopes.setdefault(owner,scope)!=scope:
            raise ValueError("cooperative owner scope conflict")
    if plan["kind"]=="hunt":
        from .shared_boundary_encounter import PURSUIT_PREY
        if plan["target"]["species"] not in PURSUIT_PREY or any(m["species"]!="orca" for m in members):
            raise ValueError("cooperative capture species")
    elif any(m["species"] not in ("humpback_whale",plan["target"]["species"]) for m in members):
        raise ValueError("cooperative defense species")
    return scopes


def _fresh(plan,now):
    if not contact.numeric(now,plan["issuedAt"],plan["expiresAt"]) or now>=plan["expiresAt"]:
        raise ValueError("cooperative plan expired")


def approval_body(plan,owner,head,snapshot_digest,approved_at):
    scopes=validate_plan(plan)
    if owner not in scopes or not _integer(head,1) or not wire.hex64(snapshot_digest):
        raise ValueError("cooperative approval identity")
    _fresh(plan,approved_at)
    return {"version":1,"owner":owner,"scope":scopes[owner],"planDigest":cap.hash_value(plan),
            "head":head,"snapshotDigest":snapshot_digest,"approvedAt":approved_at}


def _local_ready(plan,data,auth):
    scopes=validate_plan(plan)
    owner=auth["owner"]
    if scopes.get(owner)!=auth["scope"] or not contact.compatible(data,"capture" if plan["kind"]=="hunt" else "defense"):
        raise ValueError("cooperative local policy or scope")
    local={r["uuid"] for r in data["world"]["creatures"]}
    for member in [plan["target"],*participants(plan)]:
        if member["owner"]!=owner:
            if member["subject"] in local:
                raise ValueError("cooperative duplicate local ownership")
            continue
        is_target=member is plan["target"]
        row=contact.resident(data,member["subject"],member["species"],
                             capture_target=is_target and plan["kind"]=="hunt")
        if is_target:
            if plan["kind"]=="hunt" and not contact.capture.target_ready(data,row,"orca"):
                raise ValueError("cooperative target unavailable")
            continue
        purpose="guard" if member in defensive_members(plan) else "capture" if plan["kind"]=="hunt" else "defense"
        if not contact.actor_ready(data,row,purpose):
            raise ValueError("cooperative participant unavailable")
        if plan["kind"]=="defense" and row["spec"]["id"]!="humpback_whale" and not (
                row["spec"].get("school") is True and row["spec"].get("combat",{}).get("defendGroup") is True):
            raise ValueError("cooperative defender species policy")


def approve_plan(store,key,pins,plan,current_round,now):
    """Sign exact owner-local opening head; this is not a durable vote lock."""
    import json
    from . import shared_v2_store as v2
    auth=v2.guard(store.root,store.db)
    owner=wire.identity(keys.public_key(key))
    if owner!=auth["owner"] or pins.get(owner)!=keys.public_key(key) or plan["round"]!=current_round:
        raise ValueError("cooperative approval owner or round")
    sid,raw,digest=v2.head(store.db)
    _local_ready(plan,json.loads(raw),auth)
    return cap.signed(COOPERATIVE_DOMAIN,approval_body(plan,owner,sid,digest,now),key)


def read_approval(plan,owner,proof,pins,now=None):
    """Verify a single independently pinned owner's exact plan approval."""
    body=cap.verify(COOPERATIVE_DOMAIN,proof,owner,pins)
    if not isinstance(body,dict) or set(body)!={"version","owner","scope","planDigest","head","snapshotDigest","approvedAt"}:
        raise ValueError("cooperative approval shape")
    if body!=approval_body(plan,owner,body["head"],body["snapshotDigest"],body["approvedAt"]):
        raise ValueError("cooperative approval binding")
    if now is not None:
        _fresh(plan,now)
        if body["approvedAt"]>now:
            raise ValueError("cooperative future approval")
    return body


def plan_event(plan,votes,pins):
    scopes=validate_plan(plan)
    if not isinstance(votes,dict) or set(votes)!=set(scopes) or not set(scopes)<=set(pins):
        raise ValueError("cooperative missing owner approval")
    id=cap.hash_value({"domain":"cooperative-plan-journal-v1","request":plan["request"]})
    value={"id":id,"kind":COOPERATIVE_KIND,"subject":"cooperative:"+id,"plan":plan,
           "votes":votes,"pins":{o:pins[o].hex() for o in sorted(scopes)}}
    verify_plan_event(value)
    return value


def verify_plan_event(value,auth=None,approved_pins=None):
    if (not isinstance(value,dict) or set(value)!={"id","kind","subject","plan","votes","pins"}
            or value["kind"]!=COOPERATIVE_KIND):
        raise ValueError("cooperative journal shape")
    plan=value["plan"];scopes=validate_plan(plan)
    id=cap.hash_value({"domain":"cooperative-plan-journal-v1","request":plan["request"]})
    if value["id"]!=id or value["subject"]!="cooperative:"+id:
        raise ValueError("cooperative journal identity")
    if (not isinstance(value["votes"],dict) or not isinstance(value["pins"],dict)
            or set(value["votes"])!=set(scopes) or set(value["pins"])!=set(scopes)):
        raise ValueError("cooperative incomplete certificate")
    pins={}
    for owner,encoded in value["pins"].items():
        if not wire.hex64(encoded): raise ValueError("cooperative pin encoding")
        pub=bytes.fromhex(encoded)
        if wire.identity(pub)!=owner or approved_pins is not None and approved_pins.get(owner)!=pub:
            raise ValueError("cooperative pin identity")
        pins[owner]=pub
    for owner,proof in value["votes"].items():
        read_approval(plan,owner,proof,pins)
    if auth is not None and (scopes.get(auth["owner"])!=auth["scope"]
            or value["pins"].get(auth["owner"])!=auth["public"]):
        raise ValueError("cooperative journal local authority")
    return plan


def validate_plan_commit(db,current,after,event,now):
    from . import shared_resource_journal as resource, shared_v2_store as v2
    auth=resource.enrollment(db)
    plan=verify_plan_event(event,auth)
    _fresh(plan,now)
    if current!=after:
        raise ValueError("cooperative certificate cannot change ecology")
    sid,_,digest=v2.head(db)
    approval=event["votes"][auth["owner"]]["body"]
    if approval["head"]!=sid or approval["snapshotDigest"]!=digest or approval["approvedAt"]>now:
        raise ValueError("cooperative approval stale local head")
    if any(proof["body"]["approvedAt"]>now for proof in event["votes"].values()):
        raise ValueError("cooperative future approval")
    _local_ready(plan,current,auth)


def prepare_plan(store,plan,votes,pins,current_round,now):
    """Detached candidate for the existing fenced writer, not a live mailbox."""
    from . import shared_v2_store as v2
    auth=v2.guard(store.root,store.db)
    event=plan_event(plan,votes,pins)
    verify_plan_event(event,auth,pins)
    old=v2.existing(store.db,event["id"],COOPERATIVE_KIND)
    if old is not None:
        if old!=event: raise ValueError("cooperative request replay conflict")
        return None,old
    if plan["round"]!=current_round: raise ValueError("cooperative round changed")
    current=store.load()["data"]
    validate_plan_commit(store.db,current,current,event,now)
    return current,event


def capture_admission(db,data,attempt,offer,pins,now):
    """Consume a retained certificate via the existing unique contact result.

    The signed contact attempt is a committed source energy debit, not an
    approval alone. Only the existing one-remote native ABI is supported.
    An unsupported certificate must never silently fall back to solo damage.
    """
    from . import shared_v2_store as v2, shared_resource_journal as resource
    if offer["purpose"]!="capture": return None
    event_id=cap.hash_value({"domain":"cooperative-plan-journal-v1","request":offer["id"]})
    certificate=v2.existing(db,event_id,COOPERATIVE_KIND)
    if certificate is None: return None
    auth=resource.enrollment(db)
    plan=verify_plan_event(certificate,auth)
    _fresh(plan,now)
    if (plan["kind"]!="hunt" or plan["version"]!=1 or plan["request"]!=offer["id"]
            or plan["target"]!={"owner":offer["target"],"scope":offer["targetScope"],
                                "subject":offer["victim"],"species":offer["targetSpecies"]}
            or offer["source"]==offer["target"] or auth["owner"]!=offer["target"]):
        raise ValueError("cooperative capture offer binding")
    # Require the exact source and destination keys; a third owner cannot
    # be squeezed into the legacy one-remote capture/organic-escrow ABI.
    if set(certificate["pins"])!={offer["source"],offer["target"]} or any(
            pins.get(o)!=bytes.fromhex(p) for o,p in certificate["pins"].items()):
        raise ValueError("cooperative capture multiple remote owners unsupported")
    remote=[m for m in plan["members"] if m["owner"]!=offer["target"]]
    local=[m for m in plan["members"] if m["owner"]==offer["target"]]
    if (remote!=[{"owner":offer["source"],"scope":offer["sourceScope"],
                  "subject":offer["actor"],"species":"orca","role":"lead"}]
            or not 1<=len(local)<=3 or any(m["role"]!="pursue" for m in local)):
        raise ValueError("cooperative capture role not supported by native ABI")
    # Source action must occur after its signed authorization, during the
    # certificate window; the target has already retained the certificate.
    if not plan["issuedAt"]<=attempt["at"]<=now<plan["expiresAt"] or attempt["at"]<certificate["votes"][offer["source"]]["body"]["approvedAt"]:
        raise ValueError("cooperative capture source action outside approval")
    _local_ready(plan,data,auth)
    return {"certificate":event_id,"planDigest":cap.hash_value(plan),
            "localMembers":sorted(m["subject"] for m in local),
            "expiresAt":plan["expiresAt"]}


COOPERATIVE_ACTIONS_KIND="cooperative_actions"
COOPERATIVE_EXECUTION_KIND="cooperative_execution"
COOPERATIVE_COUNTER_KIND="cooperative_counter_confirmation"
COOPERATIVE_KINDS=(COOPERATIVE_KIND,COOPERATIVE_ACTIONS_KIND,COOPERATIVE_EXECUTION_KIND,COOPERATIVE_COUNTER_KIND)


def verify_action_offer(offer,pins):
    """Each participant has a distinct signed offer; the common plan is separate."""
    certificate=offer["certificate"]
    plan=verify_plan_event(certificate)
    # Bilateral transport has only two pins. The target's signed offer
    # binds the full certificate; the aggregate writer checks every pin.
    if any(certificate["pins"].get(o)!=p.hex() for o,p in pins.items() if o in (offer["source"],offer["target"])):
        raise ValueError("cooperative offer pinned identity")
    roster=defensive_members(plan) if offer["purpose"]=="guard" else plan["members"]
    if (plan["kind"]!="hunt" or offer["purpose"] not in ("capture","guard") or offer["version"]!=7
            or plan["target"]!={"owner":offer["target"],"scope":offer["targetScope"],
                                "subject":offer["victim"],"species":offer["targetSpecies"]}
            or not plan["issuedAt"]<=offer["issuedAt"]<plan["expiresAt"]
            or not any(m["owner"]==offer["source"] and m["scope"]==offer["sourceScope"]
                       and m["subject"]==offer["actor"] and m["species"]==offer["actorSpecies"] for m in roster)):
        raise ValueError("cooperative offer plan binding")
    return plan


def validate_action_source(db,current,offer,pins,now):
    from . import shared_resource_journal as resource, shared_resource_archive as archive, shared_v2_store as v2
    import json
    auth=resource.enrollment(db)
    plan=verify_action_offer(offer,pins)
    _fresh(plan,now)
    if (auth["owner"],auth["scope"])!=(offer["source"],offer["sourceScope"]):
        raise ValueError("cooperative action local owner")
    approval=offer["certificate"]["votes"][auth["owner"]]["body"]
    if approval["approvedAt"]>now or approval["head"]>v2.head(db)[0]:
        raise ValueError("cooperative source action precedes approval")
    # Other subjects belonging to this owner may have already paid their
    # own action. Validate only this actor's readiness here; the aggregate
    # writer validates the complete roster and target-local readiness.
    local={r["uuid"] for r in current["world"]["creatures"]}
    for m in [plan["target"],*participants(plan)]:
        if m["owner"]!=auth["owner"] and m["subject"] in local:
            raise ValueError("cooperative source duplicate local ownership")
    row=contact.resident(current,offer["actor"],offer["actorSpecies"])
    if not contact.compatible(current,offer["purpose"]) or not contact.actor_ready(current,row,offer["purpose"]):
        raise ValueError("cooperative source actor unavailable")
    # Persisted source debit is unique even if a new offer nonce or a
    # different transaction ID is supplied after archive or restart.
    for id,kind,subject,raw,digest,_ in archive.logical_rows(db,v2.TABLE):
        if kind!="contact_attempt": continue
        if v2.sha(raw)!=digest: raise ValueError("cooperative source history digest")
        value=json.loads(raw)
        _,old,_,_=contact.verify(value,auth)
        if (old["version"]==7 and old["certificate"]["plan"]["request"]==plan["request"]
                and old["actor"]==offer["actor"]):
            raise ValueError("cooperative source action already paid")


def action_bundle(certificate,actions,pins,*,now=None,auth=None):
    """Verify a complete set of signed, source-paid actions.

    The source signature attests its committed snapshot transition;
    it is not cryptographic proof that an untrusted device ran native code.
    The target will still have to execute and measure actual damage.
    """
    plan=verify_plan_event(certificate,auth,pins)
    if plan["kind"]!="hunt": raise ValueError("cooperative action hunt required")
    if now is not None: _fresh(plan,now)
    target=plan["target"]["owner"]
    members={m["subject"]:m for m in participants(plan) if m["owner"]!=target}
    if not isinstance(actions,dict) or set(actions)!=set(members):
        raise ValueError("cooperative action set incomplete")
    result=[];ids=set()
    for subject in sorted(members):
        member=members[subject]
        bilateral={o:pins[o] for o in (member["owner"],target)}
        d,b=contact.read_attempt(actions[subject],bilateral)
        # Historical aggregates remain readable; new admission must have
        # the exact source payment envelope on every participant.
        if now is not None and "sourceVital" not in d:
            raise ValueError("cooperative source native payment required")
        if (b["version"]!=7 or b["certificate"]!=certificate or b["actor"]!=subject
                or (b["source"],b["sourceScope"])!=(member["owner"],member["scope"])
                or b["id"] in ids
                or not plan["issuedAt"]<=d["at"]<plan["expiresAt"]
                or d["at"]<certificate["votes"][member["owner"]]["body"]["approvedAt"]
                or (now is not None and not d["at"]<=now<min(plan["expiresAt"],d["at"]+contact.CONTACT_TTL))):
            raise ValueError("cooperative action exact participant binding")
        ids.add(b["id"])
        is_guard=member in defensive_members(plan)
        if b["purpose"]!=("guard" if is_guard else "capture"):
            raise ValueError("cooperative paid role mismatch")
        row={"owner":member["owner"],"scope":member["scope"],"subject":subject,
            "role":member["role"],"actionId":b["id"],"actionDigest":cap.hash_value(d),
            "power":d["guardPower"] if is_guard else d["strikePower"],"side":contact.seam(b["source"],b["target"]),
            "contactY":d["position"][1]}
        if not is_guard:
            row["shareId"]=cap.hash_value({"domain":"cooperative-meal-share-v1","request":plan["request"],
                "owner":member["owner"],"scope":member["scope"],"subject":subject})
        result.append(row)
    return result


def actions_event(certificate,actions,pins):
    plan=certificate["plan"]
    remote=action_bundle(certificate,actions,pins)
    id=cap.hash_value({"domain":"cooperative-actions-journal-v1","request":plan["request"]})
    value={"id":id,"kind":COOPERATIVE_ACTIONS_KIND,"subject":"cooperative:"+id,
            "plan":plan,"certificate":certificate,"actions":actions,"remote":[r for r in remote if "shareId" in r],
            "pins":certificate["pins"]}
    if plan["version"]==2: value["defenders"]=[r for r in remote if "shareId" not in r]
    return value


def verify_actions_event(value,auth=None,approved_pins=None):
    fields={"id","kind","subject","plan","certificate","actions","remote","pins"}
    if isinstance(value,dict) and value.get("plan",{}).get("version")==2: fields.add("defenders")
    if (not isinstance(value,dict) or set(value)!=fields
            or value["kind"]!=COOPERATIVE_ACTIONS_KIND):
        raise ValueError("cooperative action journal shape")
    if value["pins"]!=value["certificate"]["pins"] or value["plan"]!=value["certificate"]["plan"]:
        raise ValueError("cooperative action certificate identity")
    pins={o:bytes.fromhex(p) for o,p in value["pins"].items()}
    if approved_pins is not None and any(approved_pins.get(o)!=p for o,p in pins.items()):
        raise ValueError("cooperative action journal pin identity")
    plan=verify_plan_event(value["certificate"],auth,pins)
    if auth is not None and auth["owner"]!=plan["target"]["owner"]:
        raise ValueError("cooperative action journal target authority")
    if actions_event(value["certificate"],value["actions"],pins)!=value:
        raise ValueError("cooperative action journal binding")
    return plan


def actions_candidate(current,event):
    """The aggregate journal commit owns the only creation of this intent."""
    from copy import deepcopy
    plan=event["plan"];target=plan["target"];remote=event["remote"]
    local=sorted(m["subject"] for m in plan["members"] if m["owner"]==target["owner"])
    if not remote or len(local)>3 or len({r["side"] for r in remote+event.get("defenders",[])})!=1:
        raise ValueError("cooperative encounter exceeds local reach")
    lead=next((r for r in remote if r["role"]=="lead"),remote[0])
    expires=min([plan["expiresAt"]]+[min(p["body"]["at"]+contact.CONTACT_TTL,
        p["body"]["offer"]["body"]["expiresAt"]) for p in event["actions"].values()])
    after=deepcopy(current);after.pop("commitJournal",None)
    c=next(r for r in after["world"]["creatures"] if r["uuid"]==target["subject"])
    if c.get("sharedCapture"): raise ValueError("cooperative target already reserved")
    c["sharedCapture"]={"version":1,"request":plan["request"],"source":lead["owner"],"actor":lead["subject"],
        "species":target["species"],"side":lead["side"],"contactY":lead["contactY"],
        "power":min(16.,sum(r["power"] for r in remote)),"expiresAt":expires,
        "recipientScope":lead["scope"],"donor":target["owner"],"donorScope":target["scope"],
        "mealExpiresAt":min(p["body"]["at"] for p in event["actions"].values())+120.,"strikeABI":1,
        "cooperative":{"certificate":event["certificate"]["id"],"planDigest":cap.hash_value(plan),
            "localMembers":local,"expiresAt":expires},
        "aggregate":event["id"],"remoteParticipants":remote}
    if plan["version"]==2:
        c["sharedCapture"]["defenseParticipants"]=event["defenders"]
        c["sharedCapture"]["defenseThreat"]=plan["defense"]["threat"]
    after["world"].get("lifeSummaries",{}).pop(c["uuid"],None)
    return after


def validate_actions_commit(db,current,after,event,now):
    from . import shared_resource_journal as resource, shared_v2_store as v2
    auth=resource.enrollment(db)
    plan=verify_actions_event(event,auth)
    certificate=v2.existing(db,event["certificate"]["id"],COOPERATIVE_KIND)
    if certificate!=event["certificate"]: raise ValueError("cooperative action lacks retained certificate")
    if actions_candidate(current,event)!=after: raise ValueError("cooperative action exact intent candidate")
    pins={o:bytes.fromhex(p) for o,p in event["pins"].items()}
    action_bundle(certificate,event["actions"],pins,now=now,auth=auth)
    _local_ready(plan,current,auth)
    target=contact.resident(current,plan["target"]["subject"],plan["target"]["species"],capture_target=True)
    from .shared_boundary_encounter import point
    position=point(target["pos"])
    for proof in event["actions"].values():
        d,b=contact.read_attempt(proof,pins)
        side=contact.seam(b["source"],b["target"])
        if not contact.edge(position,side,False) or contact.distance(d["position"],position,side)>contact.REACH:
            raise ValueError("cooperative target escaped before aggregate")


def verify_cooperative_event(value,auth=None,approved_pins=None):
    if value["kind"]==COOPERATIVE_ACTIONS_KIND:
        return verify_actions_event(value,auth,approved_pins)
    return verify_plan_event(value,auth,approved_pins)


def allocation_preview(plan,total_units,contributions):
    """Integer weighted per-participant shares, never a credit authorization.

    Inputs must ultimately come from a native execution receipt. This preview
    deliberately does not claim they are measured or grant a ledger write.
    """
    validate_plan(plan)
    if plan["kind"]!="hunt" or not _integer(total_units) or not isinstance(contributions,dict):
        raise ValueError("cooperative allocation shape")
    members=plan["members"]
    subjects={m["subject"] for m in members}
    if set(contributions)!=subjects or not all(_integer(w) for w in contributions.values()):
        raise ValueError("cooperative contribution mismatch")
    denominator=sum(contributions.values())
    if not denominator and total_units:
        raise ValueError("cooperative allocation without contribution")
    rows=[];remainders=[]
    for member in members:
        uid=member["subject"]
        units,remainder=divmod(total_units*contributions[uid],denominator) if denominator else (0,0)
        share=cap.hash_value({"domain":"cooperative-meal-share-v1","request":plan["request"],
                             "owner":member["owner"],"scope":member["scope"],"subject":uid})
        rows.append({"id":share,"owner":member["owner"],"scope":member["scope"],"subject":uid,"units":units})
        remainders.append(remainder)
    missing=total_units-sum(r["units"] for r in rows)
    for i in sorted(range(len(rows)),key=lambda i:(-remainders[i],i))[:missing]:
        rows[i]["units"]+=1
    return {"planDigest":cap.hash_value(plan),"totalUnits":total_units,"shares":rows,"writes":False}
