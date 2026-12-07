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
    world_limit=capacity.world_limit(dst)
    reserved=sum(runtime.whole(p["count"],1,world_limit) for p in dst["life"]["pairs"]+dst["life"]["broods"])
    # Leave room for one arriving resident and at least one child. Native
    # birth reservations still have the last word on actual brood size.
    if not capacity.admits(len(dst["world"]["creatures"]),reserved,len(dst["life"]["lineage"]),amount=2,limit=world_limit): return None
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
    world_limit=capacity.world_limit(d)
    reserved=sum(runtime.whole(p["count"],1,world_limit) for p in life["pairs"]+life["broods"])
    return capacity.admits(len(d["world"]["creatures"]),reserved,len(life["lineage"]),amount=2,limit=world_limit)


# Signed encounter intent is a preference after a real ownership handoff.
# It does not carry a health delta, death command, remote goal or resource.
INTERACTIONS=("pursuit","defense","school","territory")


def interaction(value,subject):
    if not isinstance(value,dict): raise ValueError("shared interaction")
    kind=value.get("kind")
    fields={"kind","target","actorSpecies","targetSpecies"}
    extra={"site"} if kind=="territory" else {"victim"} if kind=="defense" else set()
    if kind=="territory" and "claimRequest" in value:
        from .shared_contract import hex64
        if not hex64(value["claimRequest"]): raise ValueError("shared territory claim identity")
        extra.add("claimRequest")
    if kind not in INTERACTIONS or set(value)!=fields|extra:
        raise ValueError("shared interaction fields")
    if (not isinstance(value["target"],str) or not UUID.fullmatch(value["target"]) or value["target"]==subject
            or not isinstance(value["actorSpecies"],str) or value["actorSpecies"] not in eligibility.TRANSFER_THERMAL
            or not isinstance(value["targetSpecies"],str) or not 1<=len(value["targetSpecies"])<=80):
        raise ValueError("shared interaction identity")
    if kind=="territory" and (not isinstance(value["site"],str) or not 1<=len(value["site"])<=100):
        raise ValueError("shared interaction site")
    if kind=="defense" and (not isinstance(value["victim"],str) or not UUID.fullmatch(value["victim"])
            or value["victim"] in (subject,value["target"])):
        raise ValueError("shared interaction victim")
    return value


def food_web(repo,data):
    path=Path(repo)/"godot"/"data"/"food_web_v1.json"
    if path.stat().st_size>runtime.MAX_CATALOG: raise ValueError("boundary food web budget")
    value=json.loads(path.read_bytes())
    if value["revision"]!=data["foodWebRevision"]: raise ValueError("boundary food web revision")
    return value


def ready_actor(data,actor,kind):
    eco=data["ecology"]
    if (data["life"]["mode"]!="natural" or data["balance"]["boundaryMode"]!="open"
            or eco.get("environment_enabled") is not True
            or actor["spec"]["id"] not in eligibility.TRANSFER_THERMAL
            or actor.get("action") not in ("cruise","idle","pursuit","follow","territory","defend","intervene")
            or actor.get("combat_recover_until",0)>eco["clock"]):
        return False
    if kind in ("pursuit","defense") and not eco.get("predation_enabled"): return False
    if kind=="pursuit" and (actor.get("satiety",100)>=80 or actor["uuid"] in eco.get("hunt_cooldown",{})): return False
    if kind=="school" and (not actor["spec"].get("school") or actor.get("satiety",0)<60
            or actor.get("health",0)<55 or actor.get("energy",0)<30 or actor.get("environment_risk")): return False
    if kind=="territory" and (eco.get("territory_enabled") is False or actor["spec"].get("shape") not in PREFERRED
            or float(data["territory"].get("cooldowns",{}).get(actor["uuid"],0))>data["territory"]["clock"]
            or actor["uuid"] in data["territory"].get("retreats",{})): return False
    return True


def interaction_target_ready(data,value,side,food,biome,actor=None):
    """Target-local gates shared by selection, pre-debit and receipt.
    The actor may be absent at the target before debit; signed species are
    checked against the actual actor at source and again at import.
    """
    eco=data["ecology"];kind=value["kind"];species=value["actorSpecies"]
    if (data["life"]["mode"]!="natural" or data["balance"]["boundaryMode"]!="open"
            or eco.get("environment_enabled") is not True or side not in ("left","right")):
        return False
    if kind=="territory" and "claimRequest" in value:
        from . import shared_territory_contact as territory
        if actor is None:
            site=next((s for s in data["territory"]["sites"] if s["id"]==value["site"]),{})
            lease=site.get("remoteLease",{})
            return (lease.get("version")==2 and lease.get("request")==value["claimRequest"] and lease.get("defender")==value["target"] and lease.get("species")==species and species in food["regions"].get(biome,[]) and not site.get("owner"))
        return territory.claim_candidate(data,actor,side)==value
    try: other=resident(data,value["target"]);x,y=point(other["pos"])
    except (ValueError,KeyError,TypeError): return False
    if (other["spec"]["id"]!=value["targetSpecies"] or other["spec"]["id"] in data["world"]["installed_specs"]
            or species in data["world"]["installed_specs"]
            or (side=="left" and x>115) or (side=="right" and x<1165)
            or any(s not in food["regions"].get(biome,[]) for s in (species,other["spec"]["id"]))):
        return False
    if actor is not None:
        if actor["spec"]["id"]!=species or not ready_actor(data,actor,kind): return False
        ax,ay=point(actor["pos"])
        if math.hypot(ax-x,ay-y)>EDGE: return False
    if kind in ("pursuit","defense") and not eco.get("predation_enabled"): return False
    if kind=="pursuit":
        if (food["feedingKind"].get(species)!="predation" or species==other["spec"]["id"]
                or other["spec"]["id"] not in food["diet"].get(species,[])
                or other.get("brooding") or other.get("partner_uuid")
                or other.get("combat_recover_until",0)>eco["clock"]): return False
        # A lone migrant does not bypass the native adult-whale pack rule.
        if species=="orca" and other["spec"].get("shape") in ("whale","humpback","sperm"):
            if not any(row["uuid"]!=other["uuid"] and row["spec"]["id"]=="orca" and row.get("stage")=="adult"
                       and not row.get("protected") and not row.get("favorite") and not row.get("companion_name")
                       and row.get("health",0)>=50 and row.get("energy",0)>=30 and row.get("satiety",100)<90
                       and math.hypot(point(row["pos"])[0]-(24 if side=="left" else 1256),point(row["pos"])[1]-y)<=260
                       for row in data["world"]["creatures"]): return False
    elif kind=="defense":
        if (species not in ("humpback_whale","sperm_whale","pilot_whale")
                or other["spec"]["id"]!="orca" or other.get("combat_recover_until",0)>eco["clock"]
                or eco.get("hunt_targets",{}).get(other["uuid"])!=value["victim"]): return False
        try: victim=resident(data,value["victim"])
        except ValueError: return False
        if victim["spec"]["id"] not in food["diet"].get("orca",[]): return False
        if species=="humpback_whale" and victim["spec"].get("shape") not in ("seal","whale","humpback","sperm","pilot","shark"): return False
        if species=="sperm_whale" and victim["spec"]["id"]!="sperm_whale": return False
        if species=="pilot_whale" and not any(row["uuid"]!=other["uuid"] and row["spec"]["id"]=="pilot_whale"
                and row.get("health",0)>=50 and row.get("energy",0)>30 and math.hypot(point(row["pos"])[0]-x,point(row["pos"])[1]-y)<=200
                for row in data["world"]["creatures"]): return False
    elif kind=="school":
        # Family-only groups cannot be assembled from unrelated founders.
        # A source resident with parents is already excluded by migration.
        organization=other["spec"].get("social",{}).get("organization",{})
        if organization.get("groupStyle")=="family": return False
        if (species!=other["spec"]["id"] or not other["spec"].get("school")
                or other.get("health",0)<55 or other.get("energy",0)<30
                or other.get("action") in ("escape","surface","retreat","combat_retreat","defend","intervene","pursuit")
                or other.get("environment_risk") or actor is not None and actor["spec"]!=other["spec"]):
            return False
    else:
        if eco.get("territory_enabled") is False: return False
        sites=[site for site in data["territory"]["sites"] if site.get("id")==value["site"]]
        if len(sites)!=1: return False
        site=sites[0];sx,sy=point(site["pos"]);radius=site["radius"]
        if (site.get("owner")!=other["uuid"] or species!=other["spec"]["id"]
                or site.get("kind") not in PREFERRED.get(other["spec"].get("shape"),())
                or type(radius) not in (int,float) or not 20<=radius<=180
                or math.hypot(x-sx,y-sy)>radius or (sx if side=="left" else 1280-sx)>radius
                or site["id"] in data["territory"].get("contests",{})):
            return False
        if (other.get("action") in ("escape","surface","courtship","retreat","challenge") or other.get("partner_uuid")
                or other["uuid"] in data["territory"].get("retreats",{})
                or float(data["territory"].get("cooldowns",{}).get(other["uuid"],0))>data["territory"]["clock"]): return False
    return True


def interaction_candidates(source,target,actor_uid,repo,*,side,now=None,required=None):
    """Bounded deterministic candidate per purpose; no mutation."""
    src,dst=source["data"],target["data"]
    actor=resident(src,actor_uid);ap=point(actor["pos"])
    if side not in ("left","right") or (side=="left" and ap[0]<1165) or (side=="right" and ap[0]>115): return {}
    species=actor["spec"]["id"]
    if species not in eligibility.TRANSFER_THERMAL: return {}
    purposes=[kind for kind in INTERACTIONS if ready_actor(src,actor,kind)]
    _,desc=runtime.project(target,repo,now)
    food=food_web(repo,dst)
    if food["revision"]!=src["foodWebRevision"]: return {}
    from copy import deepcopy
    from .shared_resident_clock import rebase,snapshot_clocks
    mapped=deepcopy(actor)
    rebase(mapped,snapshot_clocks(src),snapshot_clocks(dst))
    mapped.update(pos={"$vec2":[24 if side=="left" else 1256,ap[1]]},action="cruise")
    options={}
    from . import shared_territory_contact as territory
    claim=territory.claim_candidate(dst,mapped,side,now)
    if claim is not None and (required is None or required==claim) and species in food["regions"].get(desc["biome"],[]):
        options["territory"]=((-1.0,claim["target"]),claim)
    if not purposes and not options: return {}
    for row in dst["world"]["creatures"]:
        try: other=resident(dst,row["uuid"]);bp=point(other["pos"])
        except ValueError: continue
        distance=math.hypot(1280-ap[0]+bp[0] if side=="left" else ap[0]+1280-bp[0],ap[1]-bp[1])
        if distance>EDGE: continue
        for kind in purposes:
            if kind=="territory" and claim is not None: continue
            value={"kind":kind,"target":other["uuid"],"actorSpecies":species,"targetSpecies":other["spec"]["id"]}
            if kind=="defense":
                victim=dst["ecology"].get("hunt_targets",{}).get(other["uuid"])
                if not victim or victim==actor_uid: continue
                value["victim"]=victim
            if kind=="territory":
                sites=sorted(s["id"] for s in dst["territory"]["sites"] if s.get("owner")==other["uuid"])
                if not sites: continue
                value["site"]=sites[0]
            if required is not None and value!=required: continue
            try:
                interaction(value,actor_uid)
                # Use the mapped incoming position for all target admission.
                if not interaction_target_ready(dst,value,side,food,desc["biome"],mapped): continue
            except (ValueError,KeyError,TypeError,OverflowError): continue
            score=(distance,other["uuid"])
            if kind not in options or score<options[kind][0]: options[kind]=(score,value)
    if not options or not eligibility.preview(source,target,actor_uid,repo,now,extended=True)["candidate"]: return {}
    return {kind:row[1] for kind,row in options.items()}


def interaction_receiver_ready(snapshot,offer,repo,now=None):
    _,desc=runtime.project(snapshot,repo,now)
    value=interaction(offer["interaction"],offer["subject"])
    if "claimRequest" in value:
        from .shared_territory_contact import offer_binding
        if not offer_binding(snapshot["data"],offer): return False
    return (desc==offer["descriptor"] and interaction_target_ready(snapshot["data"],value,offer["entrySide"],
            food_web(repo,snapshot["data"]),desc["biome"]))


def interaction_arrival(data,offer,actor,repo):
    try:
        value=interaction(offer["interaction"],actor["uuid"])
        if "claimRequest" in value: return None # exact import marker is separate
        if not interaction_target_ready(data,value,offer["entrySide"],food_web(repo,data),offer["descriptor"]["biome"],actor):
            return None
        kind=value["kind"];clock=data["territory" if kind=="territory" else "ecology"]["clock"]
        result={"version":1,"kind":kind,"target":value["target"],"request":offer["id"],"until":float(clock)+30.0}
        for k in ("site","victim"):
            if k in value: result[k]=value[k]
        return result
    except (OSError,ValueError,KeyError,TypeError,OverflowError): return None


def arrival_rendezvous(data,offer,actor,repo=None):
    """Deterministic owner-local admission of an optional encounter hint.

    The debit already owns the transfer. Losing a hunt or mate opportunity
    must never refuse or undo its credit. Use only the current committed
    receiving data, the verified offer and the rebased incoming resident.
    The signed offer's original catalog/diet checks ran before debit;
    the actual native planner still decides whether any contact occurs.
    """
    if "interaction" in offer:
        return interaction_arrival(data,offer,actor,repo) if repo is not None else None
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
        world_limit=capacity.world_limit(data)
        reserved=sum(runtime.whole(p["count"],1,world_limit) for p in life["pairs"]+life["broods"])
        if not capacity.admits(len(world["creatures"]),reserved,len(life["lineage"]),amount=2,limit=world_limit):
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
