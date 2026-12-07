"""Conservative preflight for a future authoritative migration executor.
A passing preview is never a permit, reservation, or network write.
"""
import math
from . import shared_runtime as runtime, shared_session as session, capacity_contract as capacity
from .world_store import validate
from .ocean_catalog import query
from .scale_roster import UUID
from .world_migration import THERMAL, validate_body_index

# Only for an explicit shared encounter or its retained ownership trail.
# Existing habitat_profile_audit_v1 modeled bounds; not empirical tolerances.
TRANSFER_THERMAL={**THERMAL,"shark":(10,30),"sperm_whale":(2,28),"pilot_whale":(5,28),
                  "common_octopus":(10,28),"clownfish":(22,31),
                  # Explicit modeled bounds from habitat_profile_audit_v1.
                  # Extended encounter/ownership trail only, not ordinary migration.
                  "greenland_shark":(-2,10),"tiger_shark":(20,30),
                  "dolphin":(8,30),"pacific_white_sided_dolphin":(6,21),
                  "beluga":(-2,12),"harbor_porpoise":(2,20),
                  "neon_fish":(18,29),"pacific_sardine":(9,24),
                  "atlantic_herring":(3,18),"atlantic_mackerel":(5,20),
                  "indian_mackerel":(22,31),"arctic_cod":(-2,7),
                  "antarctic_silverfish":(-2,5),"capelin":(-2,10),
                  "octopus":(5,29),"giant_pacific_octopus":(5,16),
                  "crab":(8,30),"hermit_crab":(15,30),"seahorse":(15,29),
                  "japanese_spider_crab":(5,18),"american_lobster":(0,20),
                  "caribbean_spiny_lobster":(22,30)}

def active_rendezvous(data,resident):
    """A bounded local encounter preference, never a remote reservation.

    A live imported actor should finish its short local encounter window
    before a new automatic export. Invalid/expired hints, missing local
    partners and disabled ecology do not keep a resident captive.
    """
    from .shared_contract import hex64
    hint=resident.get("sharedRendezvous")
    if not isinstance(hint,dict) or set(hint)-{"version","kind","target","request","until","site","victim"} or not {"version","kind","target","request","until"}<=set(hint) or type(hint["version"]) is not int or hint["version"]!=1 or not hex64(hint["request"]):
        return None
    kind=hint["kind"];uid=hint["target"]
    if kind not in ("pursuit","breeding","defense","school","territory") or not isinstance(uid,str) or not UUID.fullmatch(uid) or uid==resident["uuid"]:
        return None
    life=data["life"];eco=data["ecology"]
    if life["mode"]!="natural" or eco.get("environment_enabled") is not True:
        return None
    if kind in ("pursuit","defense") and eco.get("predation_enabled") is not True or kind=="breeding" and life.get("breeding_enabled") is not True:
        return None
    if kind=="territory" and not isinstance(hint.get("site"),str) or kind=="defense" and not isinstance(hint.get("victim"),str): return None
    clock=(life if kind=="breeding" else data["territory"] if kind=="territory" else eco)["clock"]
    until=hint["until"]
    if type(until) not in (int,float) or not math.isfinite(until) or not clock<until<=clock+30.000001:
        return None
    target=next((c for c in data["world"]["creatures"] if c["uuid"]==uid),None)
    if target is None or not _finite_at_least(target,"health",0.000001) or target.get("protected") or target.get("favorite") or target.get("companion_name"):
        return None
    row=life["lineage"].get(uid)
    if not row or row.get("death_at") is not None or row.get("removed_at") is not None:
        return None
    return hint


def preview(source,target,uid,repo,now=None,*,returning=False,extended=False):
    if not isinstance(uid,str) or not UUID.fullmatch(uid): raise ValueError("shared subject")
    source_sid,a=runtime.project(source,repo,now)
    target_sid,b=runtime.project(target,repo,now)
    src,dst=source["data"],target["data"]
    validate(src);validate(dst)
    reasons=[]
    if validate_body_index(src) is None or validate_body_index(dst) is None:
        reasons.append("structural_ledger_required")
    for d in (src,dst):
        if int(d["world"].get("population_revision",0))>=2147483646:
            reasons.append("population_revision_exhausted")
    if not session.compatibility(a,b)["allowed"] or a!=b: reasons.append("descriptor_mismatch")
    if a["mode"]!="natural" or b["mode"]!="natural": reasons.append("protected_mode")
    if any(d["balance"].get("boundaryMode")!="open" for d in (src,dst)): reasons.append("closed_boundary")
    c=next((c for c in src["world"]["creatures"] if c["uuid"]==uid),None)
    lineage=src["life"]["lineage"].get(uid)
    if not c or not lineage or lineage.get("death_at") is not None or lineage.get("removed_at") is not None:
        reasons.append("subject_unavailable")
    else:
        species=c["spec"]["id"]
        if active_rendezvous(src,c) is not None:
            reasons.append("active_local_encounter")
        # First supported transfer class reuses the audited whale/orca thermal
        # bounds. Unknown species cannot pass a generic water-quality check.
        thermal=TRANSFER_THERMAL if extended else THERMAL
        if species not in thermal:
            reasons.append("species_transfer_not_supported")
        for desc,data in ((a,src),(b,dst)):
            biome=query({"op":"ocean_biome","biomeId":desc["biome"]})["biome"]
            if not biome["runtime"]["ready"] or not biome["runtime"]["surfaceAccess"] or species not in set(biome["seedPopulation"])|set(biome["availableSpecies"])|set(biome["visitorSpecies"]):
                reasons.append("habitat_incompatible")
            if species in data["world"].get("installed_specs",{}) or species in capacity.PROXY_STOCKS:
                reasons.append("unsupported_resource")
            e=data["ecology"]
            if not e.get("environment_enabled") or e["quality"]<50 or e["oxygen"]<45 or (species in thermal and not thermal[species][0]<=e["temperature"]<=thermal[species][1]):
                reasons.append("water_conditions")
            if species not in THERMAL and species in thermal and not (type(e.get("salinity")) in (int,float) and 30<=e["salinity"]<=40):
                reasons.append("water_conditions")
        if species not in THERMAL and any(uid in (v.get("owner"),v.get("challenger")) for v in src["territory"].get("contests",{}).values()):
            reasons.append("active_territory_contest")
        if c.get("protected") or c.get("favorite") or c.get("companion_name") or c.get("stage")!="adult" or c.get("health",0)<75 or c.get("energy",0)<50 or c.get("satiety",0)<60 or c.get("brooding") or c.get("partner_uuid") or c.get("parents") or lineage.get("parents") or lineage.get("children"):
            reasons.append("subject_protected_or_dependent")
        if any(uid in p.get("parents",[]) or uid in (p.get("a"),p.get("b"),p.get("carrier")) for p in src["life"]["pairs"]+src["life"]["broods"]):
            reasons.append("active_reproduction")
        if any(uid in (s.get("owner"),s.get("source")) for s in src["territory"]["sites"]):
            reasons.append("active_territory")
    tombstone=dst["life"]["lineage"].get(uid)
    if any(c["uuid"]==uid for c in dst["world"]["creatures"]) or (tombstone is not None and not (returning and tombstone.get("removed_at") is not None and tombstone.get("death_at") is None and not tombstone.get("children"))):
        reasons.append("destination_identity_conflict")
    world_limit=capacity.world_limit(dst)
    reserved=sum(runtime.whole(p["count"],1,world_limit) for p in dst["life"]["pairs"]+dst["life"]["broods"])
    if not capacity.admits(len(dst["world"]["creatures"]),reserved,len(dst["life"]["lineage"]),limit=world_limit):
        reasons.append("destination_capacity")
    if int(dst["world"]["next_id"])>=2147483646:
        reasons.append("destination_id_exhausted")
    return {"version":1,"sourceRevision":source_sid,"targetRevision":target_sid,
            "candidate":not reasons,"reasons":sorted(set(reasons)),
            "migrationAllowed":False,"ecologyWrites":False}


# A detached two-head prerequisite check, not a conception or birth permit.
# Only the initial built-in humpback pilot is considered. Native life
# engine season/habitat checks and actual reservations are still mandatory.
def _parent_refs(row):
    refs=row.get("parents")
    if not isinstance(refs,list) or len(refs)>2 or any(not isinstance(x,str) or not UUID.fullmatch(x) for x in refs) or len(set(refs))!=len(refs):
        raise ValueError("shared parent references")
    return refs

def _known_ancestors(uid,creature,local,other):
    def row_for(key):
        rows=[table[key] for table in (local,other) if key in table]
        if not rows or any(not isinstance(row,dict) or row.get("uuid")!=key for row in rows):
            raise ValueError("shared ancestry missing")
        refs=_parent_refs(rows[0])
        if any(set(_parent_refs(row))!=set(refs) for row in rows[1:]):
            raise ValueError("shared ancestry conflict")
        return refs
    parents=row_for(uid)
    if set(_parent_refs(creature))!=set(parents):
        raise ValueError("shared resident ancestry mismatch")
    known=set(parents)
    for parent in parents:
        grandparents=row_for(parent)
        if parent in grandparents or uid in grandparents:
            raise ValueError("shared ancestry cycle")
        known.update(grandparents)
    if uid in known: raise ValueError("shared ancestry cycle")
    return known

def _finite_at_least(row,key,limit):
    value=row.get(key)
    return type(value) in (int,float) and math.isfinite(value) and value>=limit

def breeding_preview(source,target,source_uid,target_uid,repo,now=None,*,species="humpback_whale"):
    """Read-only cross-owner breeding prerequisites on two committed heads.

    A passing candidate does not authorize courtship, create offspring or
    reserve mass. Guest observation is never an ecological trust domain.
    """
    if any(not isinstance(uid,str) or not UUID.fullmatch(uid) for uid in (source_uid,target_uid)):
        raise ValueError("shared breeding subject")
    if species not in THERMAL: raise ValueError("shared breeding migration species")
    source_sid,a=runtime.project(source,repo,now)
    target_sid,b=runtime.project(target,repo,now)
    src,dst=source["data"],target["data"]
    validate(src);validate(dst)
    reasons=set()
    if a!=b: reasons.add("descriptor_mismatch")
    if a["mode"]!="natural" or b["mode"]!="natural": reasons.add("protected_mode")
    if any(d["life"].get("breeding_enabled") is not True for d in (src,dst)):
        reasons.add("breeding_disabled")
    if any(validate_body_index(d) is None or d["balance"].get("boundaryMode")!="open" for d in (src,dst)):
        reasons.add("resource_boundary")
    # Necessary global water and habitat bounds for the built-in humpback
    # pilot. Local depth-band physiology and season still belong to the
    # authoritative native breeding engine; this is not a birth permit.
    for descriptor,data in ((a,src),(b,dst)):
        e=data["ecology"]
        temp=e.get("temperature")
        lo,hi=THERMAL[species]
        if (e.get("environment_enabled") is not True or not _finite_at_least(e,"oxygen",40)
                or not _finite_at_least(e,"quality",45) or type(temp) not in (int,float)
                or not math.isfinite(temp) or not lo<=temp<=hi):
            reasons.add("breeding_water_conditions")
        biome=query({"op":"ocean_biome","biomeId":descriptor["biome"]})["biome"]
        if (not biome["runtime"]["ready"] or not biome["runtime"]["surfaceAccess"]
                or species not in set(biome["seedPopulation"])|set(biome["availableSpecies"])|set(biome["visitorSpecies"])):
            reasons.add("breeding_habitat_incompatible")
    owners=[]
    for d,peer_data,uid in ((src,dst,source_uid),(dst,src,target_uid)):
        c=next((row for row in d["world"]["creatures"] if row["uuid"]==uid),None)
        row=d["life"]["lineage"].get(uid)
        if not c or not row or row.get("death_at") is not None or row.get("removed_at") is not None:
            reasons.add("parent_unavailable")
            continue
        if any(v["uuid"]==uid for v in peer_data["world"]["creatures"]):
            reasons.add("parent_ownership_conflict")
        if c["spec"]["id"]!=species or c["spec"]["id"] in d["world"].get("installed_specs",{}):
            reasons.add("species_not_in_pilot")
        life=d["life"]
        if (c.get("stage")!="adult" or c.get("protected") is not False or c.get("favorite") or c.get("companion_name")
                or c.get("brooding") is not False or c.get("partner_uuid")!="" or c.get("action") not in ("cruise","idle")
                or not all(_finite_at_least(c,k,n) for k,n in (("health",75),("satiety",70),("energy",50)))
                or not _finite_at_least(c,"stress",0) or c["stress"]>=60
                or not _finite_at_least(c,"cooldown_until",0) or not _finite_at_least(c,"reproductive_ready_at",0)
                or not _finite_at_least(life,"clock",max(c.get("cooldown_until",0),c.get("reproductive_ready_at",0)))
                or not _finite_at_least(c,"breeding_age_until",0) or not _finite_at_least(c,"age_seconds",c.get("breeding_age_until",0))):
            reasons.add("parent_not_ready")
        if any(uid in p.get("parents",[]) or uid in (p.get("a"),p.get("b"),p.get("carrier")) for p in life["pairs"]+life["broods"]):
            reasons.add("active_reproduction")
        try:
            ancestors=_known_ancestors(uid,c,d["life"]["lineage"],peer_data["life"]["lineage"])
        except ValueError:
            ancestors=set();reasons.add("ancestry_unverified")
        owners.append((c,ancestors))
    if source_uid==target_uid: reasons.add("parent_ownership_conflict")
    if len(owners)==2:
        (x,ax),(y,ay)=owners
        if x["spec"]!=y["spec"] or {x.get("sex"),y.get("sex")}!={"female","male"}:
            reasons.add("incompatible_pair")
        if source_uid in ay or target_uid in ax or ax&ay:
            reasons.add("close_relative")
    return {"version":1,"sourceRevision":source_sid,"targetRevision":target_sid,
            "candidate":not reasons,"reasons":sorted(reasons),"breedingAllowed":False,"ecologyWrites":False}


def offspring_preview(source,target,source_uid,target_uid,repo,*,source_owner,target_owner,source_epoch,target_epoch,request_id,now=None):
    """Bind the eligible pair to one proposed offspring in the mother's world.

    Owner and epoch arguments are supplied by the offline caller, not proof
    of authority. Both signed reservations, archived identity checks, native
    season/habitat validation and resource funding remain mandatory.
    """
    from .shared_birth_identity import proposal
    from .shared_transfer_plan import hash_snapshot
    checked=breeding_preview(source,target,source_uid,target_uid,repo,now)
    if not checked["candidate"]:
        return {**checked,"birthAllowed":False,"proposal":None}
    a,b=source["data"],target["data"]
    resident=next(c for c in a["world"]["creatures"] if c["uuid"]==source_uid)
    left={"owner":source_owner,"epoch":source_epoch,"revision":checked["sourceRevision"],
          "headDigest":hash_snapshot(a),"uuid":source_uid}
    right={"owner":target_owner,"epoch":target_epoch,"revision":checked["targetRevision"],
           "headDigest":hash_snapshot(b),"uuid":target_uid}
    mother,father,home=(left,right,a) if resident["sex"]=="female" else (right,left,b)
    planned=proposal(request_id,mother,father)
    child=planned["body"]["childUUID"]
    reasons=[]
    if any(child in d["life"]["lineage"] or any(c["uuid"]==child for c in d["world"]["creatures"]) for d in (a,b)):
        reasons.append("offspring_identity_conflict")
    world_limit=capacity.world_limit(home)
    reserved=sum(runtime.whole(p["count"],1,world_limit) for p in home["life"]["pairs"]+home["life"]["broods"])
    if not capacity.admits(len(home["world"]["creatures"]),reserved,len(home["life"]["lineage"]),limit=world_limit):
        reasons.append("maternal_capacity")
    if int(home["world"]["next_id"])>=2147483646 or int(home["world"].get("population_revision",0))>=2147483646:
        reasons.append("maternal_revision_exhausted")
    return {**checked,"candidate":not reasons,"reasons":reasons,"birthAllowed":False,
            "proposal":None if reasons else planned}


def reserve_offspring_preview(journal,source,target,source_uid,target_uid,repo,*,source_owner,target_owner,source_epoch,target_epoch,request_id,now=None):
    """Offline bridge from validated snapshot pair to the signed local journal.

    This does not fence the actual running engine or reserve native mass.
    Callers must supply isolated committed snapshots and an offline journal.
    """
    from .shared_birth_reservation import Reservations
    if not isinstance(journal,Reservations):
        raise ValueError("shared birth offline journal required")
    preview=offspring_preview(source,target,source_uid,target_uid,repo,source_owner=source_owner,
        target_owner=target_owner,source_epoch=source_epoch,target_epoch=target_epoch,
        request_id=request_id,now=now)
    if not preview["candidate"]:
        return {**preview,"reservationProof":None}
    value=preview["proposal"]
    local=next((value["body"][role] for role in ("mother","father")
                if value["body"][role]["owner"]==journal.local),None)
    if local is None:
        raise ValueError("shared birth journal owner mismatch")
    proof=journal.reserve(value,local_head=local)
    return {**preview,"reservationProof":proof}
