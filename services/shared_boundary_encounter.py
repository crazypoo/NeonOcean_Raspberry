"""Owner-local cross-region encounter prerequisites, never a damage command.

The two snapshots must already come from a trusted owner-local workflow.
No remote sample is promoted to a resident. Only the existing authoritative
migration/engine transaction may establish a local ecological interaction.
"""
import json
import math
from pathlib import Path
from . import shared_runtime as runtime, shared_transfer_plan as plan
from . import shared_eligibility as eligibility
from .ocean_catalog import query
from .scale_roster import UUID
from .world_store import validate

# Same shelter preference table as territory_engine.gd. The conservative
# preview does not implement strength, displacement or ownership transfer.
PREFERRED={"octopus":("cave",),"crab":("cave",),"hermit":("shell",),"clownfish":("anemone",),"seahorse":("weed",)}
EDGE=165.0
# Explicit adult pinniped subset of the authored orca diet. Adult whales,
# large group-defense encounters and stock proxies are not a solo pilot.
# The live native engine always remains the final hunt authority.
PURSUIT_PREY=frozenset(("seal","gray_seal","harp_seal","ringed_seal","bearded_seal",
    "hooded_seal","hawaiian_monk_seal","leopard_seal","crabeater_seal",
    "weddell_seal","southern_elephant_seal","california_sea_lion"))

def pursuit_prey_ready(data,row,repo,biome):
    species=row["spec"]["id"]
    if species not in PURSUIT_PREY or row["spec"].get("shape")!="seal" or species in data["world"]["installed_specs"]:
        return False
    path=Path(repo)/"godot"/"data"/"food_web_v1.json"
    if path.stat().st_size>runtime.MAX_CATALOG: raise ValueError("boundary food web budget")
    food=json.loads(path.read_bytes())
    if (food["revision"]!=data["foodWebRevision"] or food["feedingKind"].get("orca")!="predation"
            or species not in food["diet"].get("orca",[]) or species not in food["regions"].get(biome,[])):
        return False
    return (row.get("combat_recover_until",0)<=data["ecology"]["clock"]
            and row.get("brooding") is False and not row.get("partner_uuid"))

def point(raw):
    if not isinstance(raw,dict) or set(raw)!={"$vec2"}: raise ValueError("boundary position")
    p=raw["$vec2"]
    if not isinstance(p,list) or len(p)!=2 or any(type(x) not in (float,int) or not math.isfinite(x) for x in p) or not 0<=p[0]<=1280 or not 0<=p[1]<=720:
        raise ValueError("boundary position")
    return p

def resident(data,uid):
    if not isinstance(uid,str) or not UUID.fullmatch(uid): raise ValueError("boundary resident identity")
    c=next((r for r in data["world"]["creatures"] if r["uuid"]==uid),None)
    row=data["life"]["lineage"].get(uid)
    if c is None or row is None or row.get("death_at") is not None or row.get("removed_at") is not None:
        raise ValueError("boundary resident unavailable")
    if c.get("protected") or c.get("favorite") or c.get("companion_name") or c.get("stage")!="adult" or not 0<float(c.get("health",0))<=100:
        raise ValueError("boundary resident protected or unavailable")
    return c

def preview(left,right,actor_uid,target_uid,repo,*,kind,side="left",site_id=None,now=None):
    """Pure encounter preview tied to two committed heads and a facing seam."""
    if kind not in ("pursuit","territory") or side not in ("left","right"):
        raise ValueError("boundary encounter kind")
    ls,ld=runtime.project(left,repo,now);rs,rd=runtime.project(right,repo,now)
    a,b=left["data"],right["data"]
    validate(a);validate(b)
    if ld!=rd or ld["mode"]!="natural" or any(d["balance"].get("boundaryMode")!="open" or not d["ecology"].get("environment_enabled") for d in (a,b)):
        raise ValueError("boundary encounter incompatible or protected")
    src,dst=(a,b) if side=="left" else (b,a)
    source,target=(left,right) if side=="left" else (right,left)
    actor=resident(src,actor_uid);victim=resident(dst,target_uid)
    if actor_uid==target_uid or any(r["uuid"]==actor_uid for r in dst["world"]["creatures"]) or any(r["uuid"]==target_uid for r in src["world"]["creatures"]):
        raise ValueError("boundary encounter ownership conflict")
    ap,bp=point(actor["pos"]),point(victim["pos"])
    if side=="left":
        dx=1280-ap[0]+bp[0]
    else:
        dx=ap[0]+1280-bp[0]
    distance=math.hypot(dx,ap[1]-bp[1])
    reasons=[]
    if distance>EDGE: reasons.append("outside_facing_boundary")
    species=(actor["spec"]["id"],victim["spec"]["id"])
    biome=query({"op":"ocean_biome","biomeId":ld["biome"]})["biome"]
    allowed=set(biome["seedPopulation"])|set(biome["availableSpecies"])|set(biome["visitorSpecies"])
    if any(s not in allowed or s in src["world"]["installed_specs"] or s in dst["world"]["installed_specs"] for s in species):
        reasons.append("habitat_or_custom_species")
    site=None
    if kind=="pursuit":
        path=Path(repo)/"godot"/"data"/"food_web_v1.json"
        if path.stat().st_size>runtime.MAX_CATALOG: raise ValueError("boundary food web budget")
        food=json.loads(path.read_bytes())
        if species[0]==species[1] or species[1] not in food["diet"].get(species[0],[]):
            reasons.append("not_authored_prey")
        if not src["ecology"].get("predation_enabled") or not dst["ecology"].get("predation_enabled"):
            reasons.append("predation_disabled")
    else:
        sites=[row for row in dst["territory"]["sites"] if row.get("id")==site_id]
        if len(sites)!=1 or sites[0].get("owner")!=target_uid:
            reasons.append("territory_owner_unavailable")
        else:
            s=sites[0];p=point(s["pos"])
            radius=s.get("radius")
            if type(radius) not in (int,float) or not math.isfinite(radius) or not 20<=radius<=180:
                raise ValueError("boundary shelter radius")
            if s.get("kind") not in PREFERRED.get(actor["spec"].get("shape"),()) or s.get("kind") not in PREFERRED.get(victim["spec"].get("shape"),()):
                reasons.append("shelter_incompatible")
            if math.hypot(p[0]-bp[0],p[1]-bp[1])>radius or (p[0] if side=="left" else 1280-p[0])>radius:
                reasons.append("territory_not_at_facing_edge")
            site={"id":site_id,"owner":target_uid,"kind":s["kind"],"position":p,"radius":radius}
    handoff=eligibility.preview(source,target,actor_uid,repo,now)
    # A passing candidate merely identifies a meaningful encounter. Native
    # stage diet, combat/pack, habitat, cooldown and contact rules still run
    # on the new local authority after an independent validated migration.
    return {"version":1,"kind":kind,"actor":actor_uid,"target":target_uid,"site":site,
            "leftHead":ls,"rightHead":rs,"leftDigest":plan.hash_snapshot(a),"rightDigest":plan.hash_snapshot(b),
            "distance":distance,"candidate":not reasons,"reasons":sorted(set(reasons)),
            "handoffCandidate":not reasons and handoff["candidate"],"handoffReasons":handoff["reasons"],
            "ecologyWrites":False,"damageAllowed":False,"territoryTransferAllowed":False}


def pursuit_target(source,target,actor_uid,repo,*,side,now=None,required=None):
    """Select an authored facing-edge pinniped for an eligible orca handoff.

    This only selects the migration purpose. The receiving native engine
    retains ordinary pursuit/contact/defense/feeding authority; a prey that
    swims away after source debit is not chased by remote damage commands.
    """
    src,dst=source["data"],target["data"]
    actor=resident(src,actor_uid)
    eco=src["ecology"]
    if (actor["spec"]["id"]!="orca" or actor.get("satiety",100)>=80
            or actor.get("action") not in ("cruise","pursuit")
            or actor_uid in eco.get("hunt_cooldown",{})
            or actor.get("combat_recover_until",0)>eco.get("clock",0)):
        return None
    if side not in ("left","right"): raise ValueError("boundary pursuit side")
    ap=point(actor["pos"])
    if (side=="left" and ap[0]<1165) or (side=="right" and ap[0]>115):
        return None
    candidates=[]
    _,descriptor=runtime.project(target,repo,now)
    for row in dst["world"]["creatures"]:
        uid=row["uuid"]
        if required is not None and uid!=required: continue
        if row["spec"]["id"] not in PURSUIT_PREY: continue
        try: prey=resident(dst,uid)
        except ValueError: continue
        if not pursuit_prey_ready(dst,prey,repo,descriptor["biome"]): continue
        bp=point(prey["pos"])
        dx=1280-ap[0]+bp[0] if side=="left" else ap[0]+1280-bp[0]
        distance=math.hypot(dx,ap[1]-bp[1])
        if distance<=EDGE: candidates.append((distance,uid))
    for _,uid in sorted(candidates)[:8]:
        try:
            # preview accepts geographically ordered left/right heads, not
            # source/target order. A right entry starts in the right world.
            left,right=(source,target) if side=="left" else (target,source)
            checked=preview(left,right,actor_uid,uid,repo,kind="pursuit",side=side,now=now)
        except ValueError:
            continue
        if checked["handoffCandidate"]: return uid
    return None


def pending_mate_claims(data):
    """Return locally active immigrant preferences, not mating reservations.

    A third device must not advertise another new handoff for a female
    already approached by a live immigrant. Existing committed transfers
    still settle normally; the native pairing path resolves competition.
    """
    claimed=set()
    for actor in data["world"]["creatures"]:
        if actor.get("sex")!="male" or actor.get("brooding") or actor.get("partner_uuid") or not eligibility._finite_at_least(actor,"health",75):
            continue
        hint=eligibility.active_rendezvous(data,actor)
        if hint is not None and hint["kind"]=="breeding":
            claimed.add(hint["target"])
    return claimed


def breeding_target(source,target,actor_uid,repo,*,side,now=None,required=None):
    """Select a ready female of the same supported whale species at the receiving seam.

    Only a free adult male founder migrates; conception, maternal funding,
    native courtship, gestation and birth remain entirely target-local.
    This is not a cross-owner birth permit or a remote mating command.
    """
    from . import capacity_contract as capacity
    from .world_migration import THERMAL
    src,dst=source["data"],target["data"]
    actor=resident(src,actor_uid)
    if side not in ("left","right"): raise ValueError("boundary breeding side")
    species=actor["spec"]["id"]
    if species not in THERMAL or actor.get("sex")!="male": return None
    ap=point(actor["pos"])
    if (side=="left" and ap[0]<1165) or (side=="right" and ap[0]>115): return None
    reserved=sum(runtime.whole(p["count"],1,capacity.RELEASE_RESIDENTS) for p in dst["life"]["pairs"]+dst["life"]["broods"])
    # Leave room for one arriving resident and at least one child. Native
    # birth reservations still have the last word on actual brood size.
    if not capacity.admits(len(dst["world"]["creatures"]),reserved,len(dst["life"]["lineage"]),amount=2): return None
    if not eligibility.preview(source,target,actor_uid,repo,now)["candidate"]: return None
    options=[]
    claimed=pending_mate_claims(dst)
    for candidate in dst["world"]["creatures"]:
        uid=candidate["uuid"]
        if required is not None and uid!=required: continue
        if uid in claimed or candidate["spec"]["id"]!=species or candidate.get("sex")!="female": continue
        try: mate=resident(dst,uid);bp=point(mate["pos"])
        except ValueError: continue
        dx=1280-ap[0]+bp[0] if side=="left" else ap[0]+1280-bp[0]
        distance=math.hypot(dx,ap[1]-bp[1])
        if distance<=EDGE: options.append((distance,uid))
    for _,uid in sorted(options):
        if eligibility.breeding_preview(source,target,actor_uid,uid,repo,now,species=species)["candidate"]:
            return uid
    return None


def breeding_receiver_ready(snapshot,offer,repo,now=None):
    """Current target-only admission fence for a signed rendezvous.

    A mate leaving the seam or entering an active brood prevents a new
    debit, but cannot invalidate a previously committed escrow.
    """
    from . import capacity_contract as capacity
    from .world_migration import THERMAL
    _,desc=runtime.project(snapshot,repo,now)
    d=snapshot["data"];life=d["life"];eco=d["ecology"]
    if desc!=offer["descriptor"] or desc["mode"]!="natural" or not life.get("breeding_enabled") or d["balance"]["boundaryMode"]!="open" or not eco.get("environment_enabled"):
        return False
    if offer["breedingTarget"] in pending_mate_claims(d): return False
    try: mate=resident(d,offer["breedingTarget"])
    except ValueError: return False
    species=offer.get("breedingSpecies","humpback_whale")
    if species not in THERMAL or mate["spec"]["id"]!=species or mate.get("sex")!="female" or species in d["world"].get("installed_specs",{}): return False
    x,_=point(mate["pos"])
    if (offer["entrySide"]=="left" and x>115) or (offer["entrySide"]=="right" and x<1165): return False
    if (mate.get("brooding") is not False or mate.get("partner_uuid")!=""
            or mate.get("action") not in ("cruise","idle")
            or not all(eligibility._finite_at_least(mate,k,n) for k,n in (("health",75),("satiety",70),("energy",50)))
            or not eligibility._finite_at_least(mate,"stress",0) or mate["stress"]>=60
            or not eligibility._finite_at_least(mate,"cooldown_until",0)
            or not eligibility._finite_at_least(mate,"reproductive_ready_at",0)
            or not eligibility._finite_at_least(life,"clock",max(mate["cooldown_until"],mate["reproductive_ready_at"]))
            or not eligibility._finite_at_least(mate,"breeding_age_until",0)
            or not eligibility._finite_at_least(mate,"age_seconds",mate["breeding_age_until"])):
        return False
    if not eligibility._finite_at_least(eco,"quality",50) or not eligibility._finite_at_least(eco,"oxygen",45) or not THERMAL[species][0]<=eco["temperature"]<=THERMAL[species][1]:
        return False
    uid=mate["uuid"]
    if any(uid in p.get("parents",[]) or uid in (p.get("a"),p.get("b"),p.get("carrier")) for p in life["pairs"]+life["broods"]):
        return False
    if any(c["uuid"]==offer["subject"] for c in d["world"]["creatures"]) or offer["subject"] in life["lineage"]:
        return False
    reserved=sum(runtime.whole(p["count"],1,capacity.RELEASE_RESIDENTS) for p in life["pairs"]+life["broods"])
    return capacity.admits(len(d["world"]["creatures"]),reserved,len(life["lineage"]),amount=2)


def arrival_rendezvous(data,offer,actor):
    """Deterministic owner-local admission of an optional encounter hint.

    The debit already owns the transfer. Losing a hunt or mate opportunity
    must never refuse or undo its credit. Use only the current committed
    receiving data, the verified offer and the rebased incoming resident.
    The signed offer's original catalog/diet checks ran before debit;
    the actual native planner still decides whether any contact occurs.
    """
    life=data["life"];eco=data["ecology"];world=data["world"]
    if (life["mode"]!="natural" or data["balance"]["boundaryMode"]!="open"
            or eco.get("environment_enabled") is not True):
        return None
    kind="pursuit" if "pursuitTarget" in offer else "breeding" if "breedingTarget" in offer else None
    if kind is None: return None
    field="pursuitTarget" if kind=="pursuit" else "breedingTarget"
    uid=offer[field]
    try:
        other=resident(data,uid)
        x,y=point(other["pos"])
        ax,ay=point(actor["pos"])
    except (ValueError,KeyError,TypeError,OverflowError):
        return None
    if offer.get("entrySide") not in ("left","right") or math.hypot(x-ax,y-ay)>EDGE:
        return None
    if (offer["entrySide"]=="left" and x>115) or (offer["entrySide"]=="right" and x<1165):
        return None
    if other["spec"]["id"] in world.get("installed_specs",{}):
        return None
    if kind=="pursuit":
        if (eco.get("predation_enabled") is not True or actor["spec"]["id"]!="orca"
                or actor.get("satiety",100)>=80 or other["spec"]["id"] not in PURSUIT_PREY
                or other["spec"].get("shape")!="seal" or other.get("brooding") is not False
                or other.get("partner_uuid") or other.get("combat_recover_until",0)>eco["clock"]):
            return None
        clock=eco["clock"]
    else:
        from . import capacity_contract as capacity
        species=offer.get("breedingSpecies","humpback_whale")
        if (life.get("breeding_enabled") is not True or actor["spec"]["id"]!=species
                or actor.get("sex")!="male" or other.get("sex")!="female"
                or other["spec"]!=actor["spec"] or uid in pending_mate_claims(data)):
            return None
        for parent in (actor,other):
            if (parent.get("brooding") is not False or parent.get("partner_uuid")!=""
                    or parent.get("action") not in ("cruise","idle")
                    or not all(eligibility._finite_at_least(parent,k,n) for k,n in (("health",75),("satiety",70),("energy",50)))
                    or not eligibility._finite_at_least(parent,"stress",0) or parent["stress"]>=60
                    or not eligibility._finite_at_least(parent,"cooldown_until",0)
                    or not eligibility._finite_at_least(parent,"reproductive_ready_at",0)
                    or life["clock"]<max(parent["cooldown_until"],parent["reproductive_ready_at"])
                    or not eligibility._finite_at_least(parent,"breeding_age_until",0)
                    or not eligibility._finite_at_least(parent,"age_seconds",parent["breeding_age_until"])):
                return None
        if any(uid in p.get("parents",[]) or uid in (p.get("a"),p.get("b"),p.get("carrier")) for p in life["pairs"]+life["broods"]):
            return None
        reserved=sum(runtime.whole(p["count"],1,capacity.RELEASE_RESIDENTS) for p in life["pairs"]+life["broods"])
        if not capacity.admits(len(world["creatures"]),reserved,len(life["lineage"]),amount=2):
            return None
        clock=life["clock"]
    return {"version":1,"kind":kind,"target":uid,"request":offer["id"],"until":float(clock)+30.0}


def pursuit_receiver_ready(snapshot,offer,repo,now=None):
    """Recheck the live receiving prey and seam before authorizing a debit.

    The eventual native hunt is still decided by the receiving engine.
    A committed escrow is never invalidated merely because prey moved.
    """
    _,desc=runtime.project(snapshot,repo,now)
    d=snapshot["data"];eco=d["ecology"]
    if desc!=offer["descriptor"] or desc["mode"]!="natural" or d["balance"]["boundaryMode"]!="open" or not eco.get("environment_enabled") or not eco.get("predation_enabled"):
        return False
    try: prey=resident(d,offer["pursuitTarget"])
    except ValueError: return False
    if not pursuit_prey_ready(d,prey,repo,desc["biome"]): return False
    x,_=point(prey["pos"])
    return (offer["entrySide"]=="left" and x<=115) or (offer["entrySide"]=="right" and x>=1165)
