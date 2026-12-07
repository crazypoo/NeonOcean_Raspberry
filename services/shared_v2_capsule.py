"""V2 single-resident escrow protocol: no target snapshot lock.

Only signed, already-debited independent adult founder capsules can arrive.
Target acceptance is checked against its CURRENT compatible inventory;
an unsuitable destination leaves the capsule in transit.
"""
import hashlib
import math
import time
from copy import deepcopy
from . import shared_transaction as tx, shared_contract as wire, shared_identity as keys
from . import shared_runtime as runtime, shared_transfer_plan as plan, capacity_contract as capacity
from .world_store import validate, validate_tree
from .world_migration import THERMAL, validate_body_index
from .shared_eligibility import TRANSFER_THERMAL
from .ocean_catalog import query
from .scale_roster import UUID
from .shared_ledger_gate import require_inventory

LIMIT=256*1024
OFFER_SECONDS=120
CLOCK_SKEW=5
MAX_GENERATION=2147483645  # reserve the final value for an exact terminal refund

def generation(offer):
    """Legacy first transfer=0, legacy return=1; subsequent returns explicit."""
    if "retryOf" in offer:
        ref=offer["retryOf"]
        if ("returnOf" in offer or "forwardOf" in offer or not isinstance(ref,dict)
                or set(ref) not in ({"id","capsuleDigest","generation","sourceScope","targetScope","refusalDigest"},{"id","capsuleDigest","generation","sourceScope","targetScope","refusalDigest","returnOf"})
                or not all(wire.hex64(ref[k]) for k in ("id","capsuleDigest","sourceScope","targetScope","refusalDigest"))
                or ref["id"]==offer["id"] or type(ref["generation"]) is not int
                or not 2<=ref["generation"]<=MAX_GENERATION
                or ref["targetScope"]!=offer["targetScope"]):
            raise ValueError("v2 retry generation")
        if "returnOf" in ref:
            original=generation({"id":ref["id"],"returnOf":ref["returnOf"]})
            if original<1 or original>=ref["generation"] or (ref["generation"]-original)%2:
                raise ValueError("v2 retry historical return generation")
        return ref["generation"]
    if "forwardOf" in offer:
        ref=offer["forwardOf"]
        if ("returnOf" in offer or not isinstance(ref,dict)
                or set(ref) not in ({"id","capsuleDigest","generation","previousSource","sourceScope","receiptDigest"},{"id","capsuleDigest","generation","previousSource","sourceScope","receiptDigest","refunded"})
                or ("refunded" in ref and ref["refunded"] is not True)
                or not all(wire.hex64(ref[k]) for k in ("id","capsuleDigest","previousSource","sourceScope","receiptDigest"))
                or ref["id"]==offer["id"] or ref["previousSource"] in (offer["source"],offer["target"])
                or type(ref["generation"]) is not int or not (2 if ref.get("refunded") else 1)<=ref["generation"]<=MAX_GENERATION):
            raise ValueError("v2 forward generation")
        return ref["generation"]
    prior=offer.get("returnOf")
    if prior is None: return 0
    if not isinstance(prior,dict) or set(prior) not in ({"id","capsuleDigest"},{"id","capsuleDigest","generation"},{"id","capsuleDigest","generation","trail"}):
        raise ValueError("v2 return generation")
    if not all(wire.hex64(prior[k]) for k in ("id","capsuleDigest")) or prior["id"]==offer["id"]:
        raise ValueError("v2 return generation")
    n=prior.get("generation",1)
    if "trail" in prior:
        from .shared_ownership_trail import shape
        shape(prior)
    if type(n) is not int or not 1<=n<=MAX_GENERATION or ("generation" in prior and n<2):
        raise ValueError("v2 return generation")
    return n

def is_return(offer):
    return "returnOf" in offer or ("retryOf" in offer and "returnOf" in offer["retryOf"])

def next_reference(capsule):
    offer=capsule["body"]["offer"]["body"]
    n=generation(offer)+1
    if n>MAX_GENERATION: raise ValueError("v2 return generation capacity")
    ref={"id":offer["id"],"capsuleDigest":hash_value(capsule)}
    if n>=2: ref["generation"]=n
    return ref

def hash_value(value):
    return hashlib.sha256(tx.canonical(value)).hexdigest()

def message(kind,body):
    return b"NeonOcean-SHARED-CAPSULE-V2\n"+kind.encode("ascii")+b"\n"+hash_value(body).encode("ascii")

def signed(kind,body,key):
    return {"body":body,"proof":keys.sign(key,message(kind,body)).hex()}

def verify(kind,envelope,owner,pins):
    if not isinstance(envelope,dict) or set(envelope)!={"body","proof"} or len(tx.canonical(envelope))>LIMIT:
        raise ValueError("v2 capsule envelope")
    pub=pins.get(owner)
    proof=envelope["proof"]
    if not isinstance(pub,bytes) or wire.identity(pub)!=owner or not isinstance(proof,str) or not tx.HEX128.fullmatch(proof) or not keys.verify(pub,message(kind,envelope["body"]),bytes.fromhex(proof)):
        raise ValueError("v2 capsule signature")
    return envelope["body"]

def scope(owner,world_id,path_digest):
    if not wire.hex64(owner) or not wire.hex64(path_digest) or not isinstance(world_id,str) or not (world_id=="legacy" or UUID.fullmatch(world_id)):
        raise ValueError("v2 world identity")
    return hash_value({"owner":owner,"world":world_id,"pathDigest":path_digest})

def offer(snapshot,repo,key,world_scope,source,subject,id,now=None,*,return_of=None,target_activation=None,entry_side=None,archived_tombstone=None,pursuit_target=None,breeding_target=None,forward_of=None,breeding_species=None,retry_of=None,interaction=None):
    owner=wire.identity(keys.public_key(key))
    if not all(wire.hex64(v) for v in (source,id,world_scope)) or source==owner or not isinstance(subject,str) or not UUID.fullmatch(subject):
        raise ValueError("v2 offer identity")
    stamp=time.time() if now is None else now
    sid,desc=runtime.project(snapshot,repo,stamp)
    data=snapshot["data"]
    tombstone=data["life"]["lineage"].get(subject)
    returning=return_of is not None or (isinstance(retry_of,dict) and "returnOf" in retry_of)
    if archived_tombstone is not None:
        if not returning or tombstone is not None or archived_tombstone.get("uuid")!=subject:
            raise ValueError("v2 archived return tombstone binding")
        tombstone=archived_tombstone
    if not returning and tombstone is not None: raise ValueError("v2 destination identity")
    from .shared_ownership_trail import original_destination
    expected_departure=original_destination({"source":source,"returnOf":return_of,"retryOf":retry_of or {}}) if returning else source
    if returning and (not tombstone or tombstone.get("removed_at") is None or tombstone.get("death_at") is not None or tombstone.get("migration_to")!=expected_departure):
        raise ValueError("v2 return tombstone")
    body={"version":2,"id":id,"source":source,"target":owner,
        "targetScope":world_scope,"subject":subject,"head":sid,
        "headDigest":plan.hash_snapshot(data),"headSavedAt":snapshot["savedAt"],
        "issuedAt":stamp,"expiresAt":stamp+OFFER_SECONDS,"descriptor":desc}
    if return_of is not None: body["returnOf"]=return_of
    if forward_of is not None:
        body["forwardOf"]=forward_of
        generation(body)
        if entry_side is None or target_activation is None: raise ValueError("v2 forward requires activated seam")
    if retry_of is not None:
        body["retryOf"]=retry_of
        generation(body)
        if entry_side is None or target_activation is None: raise ValueError("v2 retry requires activated seam")
    if target_activation is not None: body["targetActivation"]=validate_activation(target_activation)
    if entry_side is not None:
        if entry_side not in ("left","right") or target_activation is None: raise ValueError("v2 entry side or activation")
        body["entrySide"]=entry_side
    if pursuit_target is not None:
        if entry_side is None or return_of is not None or not isinstance(pursuit_target,str) or not UUID.fullmatch(pursuit_target) or pursuit_target==subject:
            raise ValueError("v2 pursuit target binding")
        body["pursuitTarget"]=pursuit_target
    if breeding_target is not None:
        if entry_side is None or return_of is not None or pursuit_target is not None or not isinstance(breeding_target,str) or not UUID.fullmatch(breeding_target) or breeding_target==subject:
            raise ValueError("v2 breeding target binding")
        body["breedingTarget"]=breeding_target
        if breeding_species is not None:
            if breeding_species not in THERMAL: raise ValueError("v2 breeding species")
            body["breedingSpecies"]=breeding_species
    elif breeding_species is not None: raise ValueError("v2 breeding species without target")
    if interaction is not None:
        if entry_side is None or returning or retry_of is not None or pursuit_target is not None or breeding_target is not None:
            raise ValueError("v2 interaction purpose conflict")
        from .shared_boundary_encounter import interaction as check
        body["interaction"]=check(interaction,subject)
    return signed("offer",body,key)

def validate_activation(value):
    if (not isinstance(value,dict) or set(value)!={"worldId","worldEpoch","controlRevision"}
            or not isinstance(value["worldId"],str) or not (value["worldId"]=="legacy" or UUID.fullmatch(value["worldId"]))
            or any(type(value[k]) is not int or not 0<=value[k]<=2147483646 for k in ("worldEpoch","controlRevision"))):
        raise ValueError("v2 target activation")
    return value

def read_offer(envelope,pins):
    body=envelope["body"]
    fields={"version","id","source","target","targetScope","subject","head","headDigest","headSavedAt","issuedAt","expiresAt","descriptor"}
    if not fields<=set(body) or set(body)-fields-{"returnOf","targetActivation","entrySide","pursuitTarget","breedingTarget","forwardOf","breedingSpecies","retryOf","interaction"} or type(body["version"]) is not int or body["version"]!=2 or not all(wire.hex64(body[k]) for k in ("id","source","target","targetScope","headDigest")) or body["source"]==body["target"] or not isinstance(body["subject"],str) or not UUID.fullmatch(body["subject"]) or type(body["head"]) is not int or not 1<=body["head"]<=tx.MAX_REV:
        raise ValueError("v2 offer fields")
    if any(type(body[k]) not in (int,float) or not math.isfinite(body[k]) or body[k]<0 for k in ("headSavedAt","issuedAt","expiresAt")) or body["expiresAt"]!=body["issuedAt"]+OFFER_SECONDS or not 0<=body["issuedAt"]-body["headSavedAt"]<=120:
        raise ValueError("v2 offer clock binding")
    if "returnOf" in body:
        if body["returnOf"] is None: raise ValueError("v2 return generation")
        generation(body)
    if "retryOf" in body:
        generation(body)
        if "entrySide" not in body or "targetActivation" not in body: raise ValueError("v2 retry requires activated seam")
    if "forwardOf" in body:
        generation(body)
        if "entrySide" not in body or "targetActivation" not in body: raise ValueError("v2 forward requires activated seam")
    if "targetActivation" in body: validate_activation(body["targetActivation"])
    if "entrySide" in body and (body["entrySide"] not in ("left","right") or "targetActivation" not in body): raise ValueError("v2 entry side or activation")
    if "pursuitTarget" in body and ("entrySide" not in body or "returnOf" in body or not isinstance(body["pursuitTarget"],str) or not UUID.fullmatch(body["pursuitTarget"]) or body["pursuitTarget"]==body["subject"]):
        raise ValueError("v2 pursuit target binding")
    if "breedingTarget" in body and ("entrySide" not in body or "returnOf" in body or "pursuitTarget" in body or not isinstance(body["breedingTarget"],str) or not UUID.fullmatch(body["breedingTarget"]) or body["breedingTarget"]==body["subject"]):
        raise ValueError("v2 breeding target binding")
    if "breedingSpecies" in body and ("breedingTarget" not in body or not isinstance(body["breedingSpecies"],str) or body["breedingSpecies"] not in THERMAL):
        raise ValueError("v2 breeding species")
    if "interaction" in body:
        if "entrySide" not in body or any(k in body for k in ("returnOf","retryOf","pursuitTarget","breedingTarget")):
            raise ValueError("v2 interaction purpose conflict")
        from .shared_boundary_encounter import interaction
        interaction(body["interaction"],body["subject"])
    from .shared_session import descriptor
    if descriptor(body["descriptor"])!=body["descriptor"]: raise ValueError("v2 offer descriptor")
    verified=verify("offer",envelope,body["target"],pins)
    from . import shared_ownership_trail as trail
    if trail.historical(body): trail.verify(body,pins)
    return verified

def recheck_receipt(before,after,moved,direction):
    """Recalculate only the transfer-related diagnostic equations.
    Preserve all pre-existing residuals; do not certify a new native model.
    """
    g=deepcopy(before["balance"]["sixPoolGate"])
    b=after["balance"];m=b["materialLedger"];s=b["bodyShadow"]
    sign=1 if direction=="In" else -1
    total=sum(moved.values())
    g["current"]+=sign*total
    g["input" if sign==1 else "output"]+=total
    g["residual"]=g["current"]-(g["opening"]+g["input"]-g["output"])
    g["tolerance"]=max(.005,max(abs(g["input"]),abs(g["output"]))*1e-8)
    body_in=sum(s[k] for k in ("founders","births","growth","immigration"))
    body_out=sum(s[k] for k in ("shrinkage","deaths","removals","emigration"))
    g["bodyTolerance"]=max(.002,max(body_in,body_out)*1e-8)
    g["bodyResidual"]=b["bodyShadowCurrent"]-(s["opening"]+body_in-body_out)
    for k in ("digest","gut","mineral"):
        g["poolChecks"][k]["tolerance"]=max(.002,m[k+"In"]*1e-8)
    g["poolTolerance"]=max(g["poolChecks"][k]["tolerance"] for k in ("digest","gut","mineral"))
    g["poolChecks"]["five"]["tolerance"]=max(.005,m["externalInput"]*1e-8)
    b["sixPoolGate"]=g
    require_inventory(after)

def verify_admission(proof,offered,pins,nonce=None):
    offer=read_offer(offered,pins)
    body=verify("admission",proof,offer["target"],pins)
    if (not isinstance(body,dict) or set(body)!={"version","id","offerDigest","nonce","activation"}
            or type(body["version"]) is not int or body["version"]!=2
            or body["id"]!=offer["id"] or body["offerDigest"]!=hash_value(offered)
            or not wire.hex64(body["nonce"]) or (nonce is not None and body["nonce"]!=nonce)):
        raise ValueError("v2 admission proof binding")
    activation=validate_activation(body["activation"])
    if "targetActivation" in offer and activation!=offer["targetActivation"]:
        raise ValueError("v2 stale target activation")
    return body

def entry_position(c,side):
    """Map a committed facing-edge resident to the opposite region's entry.

    This is an explicit horizontal logical seam for a configured pair,
    not proof of physical display adjacency. Do not clamp bad habitat
    positions or extrapolate a crossing from an interior snapshot.
    """
    if side not in ("left","right"): raise ValueError("v2 entry side")
    pos=c["pos"]["$vec2"]
    lo,hi=c["spec"]["min_y"],c["spec"]["max_y"]
    if not isinstance(pos,list) or len(pos)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) for x in (*pos,lo,hi)):
        raise ValueError("v2 entry position")
    x,y=pos
    if not 0<=lo<=y<=hi<=720 or not 0<=x<=1280 or (side=="left" and x<1165) or (side=="right" and x>115):
        raise ValueError("v2 source outside facing edge or habitat")
    return {"$vec2":[24.0 if side=="left" else 1256.0,float(y)]}

def debit(source,target,offered,key,pins,world_scope,repo,now=None,*,returning=False):
    """Return detached candidate and signed capsule; caller MUST commit
    both atomically before releasing the capsule to another owner."""
    o=read_offer(offered,pins);owner=wire.identity(keys.public_key(key))
    if returning!=is_return(o): raise ValueError("v2 return authorization")
    if owner!=o["source"] or not wire.hex64(world_scope): raise ValueError("v2 source owner")
    if "forwardOf" in o and o["forwardOf"]["sourceScope"]!=world_scope: raise ValueError("v2 forward source scope")
    if "retryOf" in o and o["retryOf"]["sourceScope"]!=world_scope: raise ValueError("v2 retry source scope")
    stamp=time.time() if now is None else now
    if type(stamp) not in (int,float) or not math.isfinite(stamp) or not o["issuedAt"]-CLOCK_SKEW<=stamp<o["expiresAt"]:
        raise ValueError("v2 offer expired or clock skew")
    if target["snapshotId"]!=o["head"] or target["savedAt"]!=o["headSavedAt"] or plan.hash_snapshot(target["data"])!=o["headDigest"]:
        raise ValueError("v2 offered snapshot changed")
    sid,desc=runtime.project(source,repo,now)
    if desc!=o["descriptor"]: raise ValueError("v2 source descriptor")
    p=plan.plan(source,target,o["subject"],repo,source_owner=owner,target_owner=o["target"],
        source_epoch=world_scope,target_epoch=o["targetScope"],request_id=o["id"],now=now,returning=returning,
        extended=any(k in o for k in ("interaction","returnOf","forwardOf","retryOf")))
    if not p["candidate"]: raise ValueError("v2 source eligibility: "+",".join(p["reasons"]))
    data=source["data"];uid=o["subject"]
    c=next(c for c in data["world"]["creatures"] if c["uuid"]==uid)
    if "entrySide" in o: entry_position(c,o["entrySide"])
    if "pursuitTarget" in o:
        from .shared_boundary_encounter import pursuit_target
        if pursuit_target(source,target,uid,repo,side=o["entrySide"],now=now,required=o["pursuitTarget"])!=o["pursuitTarget"]:
            raise ValueError("v2 pursuit no longer eligible")
    if "breedingTarget" in o:
        from .shared_boundary_encounter import breeding_target
        if c["spec"]["id"]!=o.get("breedingSpecies","humpback_whale") or breeding_target(source,target,uid,repo,side=o["entrySide"],now=now,required=o["breedingTarget"])!=o["breedingTarget"]:
            raise ValueError("v2 breeding rendezvous no longer eligible")
    if "interaction" in o:
        from .shared_boundary_encounter import interaction_candidates
        wanted=o["interaction"]
        from .shared_territory_contact import offer_binding
        if not offer_binding(target["data"],o,world_scope): raise ValueError("v2 reserved territory source scope")
        if interaction_candidates(source,target,uid,repo,side=o["entrySide"],now=now,required=wanted).get(wanted["kind"])!=wanted:
            raise ValueError("v2 interaction no longer eligible")
    moved=p["manifest"]["moved"]
    body={"version":2,"offer":offered,"sourceScope":world_scope,
          "sourceHead":sid,"sourceDigest":plan.hash_snapshot(data),
          "creature":deepcopy(c),"lineage":deepcopy(data["life"]["lineage"][uid]),
          "visual":deepcopy(data["world"].get("visuals",{}).get(uid)),
          "clocks":{"life":data["life"]["clock"],"ecology":data["ecology"]["clock"],"world":data["world"]["elapsed"]},
          "mass":moved}
    after=p["sourceAfter"]
    recheck_receipt(data,after,moved,"Out")
    capsule=signed("escrow",body,key)
    if len(tx.canonical(capsule))>LIMIT: raise ValueError("v2 capsule size")
    return after,capsule

def read_capsule(capsule,pins):
    body=capsule["body"]
    if set(body)!={"version","offer","sourceScope","sourceHead","sourceDigest","creature","lineage","visual","clocks","mass"} or type(body["version"]) is not int or body["version"]!=2 or not wire.hex64(body["sourceScope"]) or not wire.hex64(body["sourceDigest"]) or type(body["sourceHead"]) is not int or not 1<=body["sourceHead"]<=tx.MAX_REV:
        raise ValueError("v2 escrow fields")
    o=read_offer(body["offer"],pins);verify("escrow",capsule,o["source"],pins)
    if "forwardOf" in o and o["forwardOf"]["sourceScope"]!=body["sourceScope"]: raise ValueError("v2 forward capsule scope")
    if "retryOf" in o and o["retryOf"]["sourceScope"]!=body["sourceScope"]: raise ValueError("v2 retry capsule scope")
    from . import shared_ownership_trail as trail
    if trail.historical(o) and trail.verify(o,pins)[2]!=body["sourceScope"]:
        raise ValueError("v2 historical return capsule scope")
    c=body["creature"];row=body["lineage"]
    validate_tree(body)
    if c["uuid"]!=o["subject"] or row["uuid"]!=o["subject"] or c["spec"]["id"]!=row["species_id"] or row.get("death_at") is not None or row.get("removed_at") is not None or c.get("parents") or row.get("parents") or row.get("children"):
        raise ValueError("v2 escrow resident identity")
    if set(body["clocks"])!={"life","ecology","world"} or any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in body["clocks"].values()):
        raise ValueError("v2 escrow clocks")
    moved={"digest":plan.mass(c.get("digest_mass",0)),"gut":plan.mass(c.get("gut_waste",0)),"body":plan.mass(c["structural_mass"])}
    if moved!=body["mass"] or moved["body"]>10000: raise ValueError("v2 escrow mass")
    if c.get("protected") or c.get("favorite") or c.get("companion_name") or c.get("stage")!="adult" or c.get("brooding") or c.get("partner_uuid") or c.get("health",0)<75 or c.get("energy",0)<50 or c.get("satiety",0)<60:
        raise ValueError("v2 escrow dependent resident")
    if "entrySide" in o: entry_position(c,o["entrySide"])
    if "pursuitTarget" in o and (c["spec"]["id"]!="orca" or c["satiety"]>=80 or c.get("action") not in ("cruise","pursuit")):
        raise ValueError("v2 pursuit capsule actor")
    if "breedingTarget" in o and (c["spec"]["id"]!=o.get("breedingSpecies","humpback_whale") or c.get("sex")!="male"):
        raise ValueError("v2 breeding capsule actor")
    if c["spec"]["id"] not in THERMAL and (c["spec"]["id"] not in TRANSFER_THERMAL or not any(k in o for k in ("interaction","returnOf","forwardOf","retryOf"))):
        raise ValueError("v2 extended species purpose")
    if "interaction" in o and c["spec"]["id"]!=o["interaction"]["actorSpecies"]:
        raise ValueError("v2 interaction capsule actor")
    return body,o

def refusal_body(capsule):
    body=capsule["body"];o=body["offer"]["body"]
    return {"version":2,"id":o["id"],"capsuleDigest":hash_value(capsule),
            "sourceScope":body["sourceScope"],"targetScope":o["targetScope"]}

def verify_refusal(capsule,proof,pins):
    body,o=read_capsule(capsule,pins)
    if verify("refused",proof,o["target"],pins)!=refusal_body(capsule):
        raise ValueError("v2 refund refusal binding")
    return proof

def credit(snapshot,capsule,key,pins,world_scope,repo,now=None,*,returning=False,refusal=None,refund_tombstone=None,return_tombstone=None):
    body,o=read_capsule(capsule,pins)
    if returning!=is_return(o): raise ValueError("v2 return authorization")
    owner=wire.identity(keys.public_key(key))
    refund=refusal is not None
    if refund:
        verify_refusal(capsule,refusal,pins)
        if owner!=o["source"] or world_scope!=body["sourceScope"]: raise ValueError("v2 refund source scope")
    elif owner!=o["target"] or world_scope!=o["targetScope"]:
        raise ValueError("v2 target scope")
    sid,desc=runtime.project(snapshot,repo,now)
    if not refund and desc!=o["descriptor"]: raise ValueError("v2 target descriptor changed")
    before=snapshot["data"];uid=o["subject"];data=deepcopy(before)
    w,l,e,b=data["world"],data["life"],data["ecology"],data["balance"]
    c=deepcopy(body["creature"]);species=c["spec"]["id"]
    biome=query({"op":"ocean_biome","biomeId":desc["biome"]})["biome"]
    if species not in TRANSFER_THERMAL or not biome["runtime"]["ready"] or not biome["runtime"]["surfaceAccess"] or species not in set(biome["seedPopulation"])|set(biome["availableSpecies"])|set(biome["visitorSpecies"]) or species in w["installed_specs"] or species in capacity.PROXY_STOCKS:
        raise ValueError("v2 target habitat")
    if l["mode"]!="natural" or b["boundaryMode"]!="open" or not e["environment_enabled"] or e["quality"]<50 or e["oxygen"]<45 or not TRANSFER_THERMAL[species][0]<=e["temperature"]<=TRANSFER_THERMAL[species][1]:
        raise ValueError("v2 target water or policy")
    if species not in THERMAL and not (type(e.get("salinity")) in (int,float) and 30<=e["salinity"]<=40):
        raise ValueError("v2 target salinity")
    tombstone=l["lineage"].get(uid)
    if return_tombstone is not None:
        if (not returning or refund or tombstone is not None or return_tombstone.get("uuid")!=uid
                or return_tombstone.get("species_id")!=species):
            raise ValueError("v2 archived return tombstone binding")
        tombstone=return_tombstone
    if refund_tombstone is not None:
        if not refund or tombstone is not None or refund_tombstone.get("uuid")!=uid:
            raise ValueError("v2 archived refund tombstone binding")
        tombstone=refund_tombstone
    if any(x["uuid"]==uid for x in w["creatures"]) or (tombstone is not None and not (returning or refund)): raise ValueError("v2 target duplicate subject")
    from .shared_ownership_trail import original_destination
    if (returning or refund) and (not tombstone or tombstone.get("removed_at") is None or tombstone.get("death_at") is not None or tombstone.get("migration_to")!=(o["target"] if refund else original_destination(o)) or tombstone.get("children")):
        raise ValueError("v2 return tombstone")
    world_limit=capacity.world_limit(data)
    reserved=sum(runtime.whole(p["count"],1,world_limit) for p in l["pairs"]+l["broods"])
    if not capacity.admits(len(w["creatures"]),reserved,len(l["lineage"]),limit=world_limit) or int(w["next_id"])>=2147483646 or int(w.get("population_revision",0))>=2147483646:
        raise ValueError("v2 target capacity")
    from .shared_resident_clock import rebase,snapshot_clocks
    rebase(c,body["clocks"],snapshot_clocks(before))
    position=entry_position(c,o["entrySide"]) if not refund and "entrySide" in o else {"$vec2":[640.0,(float(c["spec"]["min_y"])+float(c["spec"]["max_y"]))/2]}
    c.update(id=int(w["next_id"]),pos=position,vel={"$vec2":[0.0,0.0]},action="cruise",offscreen_dt=0.0)
    # Retain the signed handoff's intended local encounter, not an attack
    # or conception command. Native planners independently choose viable
    # targets. A refund or later move never carries the old hint.
    if not refund:
        from .shared_boundary_encounter import arrival_rendezvous
        hint=arrival_rendezvous(before,o,c,repo)
        if hint is not None: c["sharedRendezvous"]=hint
        from .shared_territory_contact import arrival_claim
        claim=arrival_claim(before,o,body["sourceScope"])
        if claim is not None: c["sharedTerritoryClaim"]=claim
    w["next_id"]=c["id"]+1
    w["creatures"].append(c)
    row=deepcopy(body["lineage"]);row.pop("migration_to",None);row.pop("age_at_removal",None)
    row["removed_at"]=None
    if not refund: row["migration_from"]=o["source"]
    l["lineage"][uid]=row
    if returning or refund: data["archiveCandidates"]=[x for x in data.get("archiveCandidates",[]) if x!=uid]
    if isinstance(body["visual"],dict): w.setdefault("visuals",{})[uid]=deepcopy(body["visual"])
    w["population_revision"]=int(w.get("population_revision",0))+1;w["population_receipts"]={}
    for k in ("currentTrophicCandidates","currentInteractionCandidates"): w.pop(k,None)
    data.pop("commitJournal",None);b.pop("sixPoolShadow",None);b.pop("sixPoolGate",None)
    moved=body["mass"];m=b["materialLedger"]
    for k in ("digest","gut"): m[k+"In"]+=moved[k]
    m["externalInput"]+=moved["digest"]+moved["gut"]
    b["bodyShadowMasses"][uid]=moved["body"]
    b["bodyShadow"]["immigration"]+=moved["body"]
    b["bodyShadowCurrent"]=math.fsum(b["bodyShadowMasses"].values())
    recheck_receipt(before,data,moved,"In")
    a,z=plan.totals(before),plan.totals(data)
    if any(not plan.close(z[k]-a[k],moved[k]) for k in plan.POOLS): raise ValueError("v2 arrival conservation")
    validate(data)
    return data
