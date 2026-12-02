"""Conservative preflight for a future authoritative migration executor.
A passing preview is never a permit, reservation, or network write.
"""
from . import shared_runtime as runtime, shared_session as session, capacity_contract as capacity
from .world_store import validate
from .ocean_catalog import query
from .scale_roster import UUID

def preview(source,target,uid,repo,now=None):
    if not isinstance(uid,str) or not UUID.fullmatch(uid): raise ValueError("shared subject")
    source_sid,a=runtime.project(source,repo,now)
    target_sid,b=runtime.project(target,repo,now)
    src,dst=source["data"],target["data"]
    validate(src);validate(dst)
    reasons=[]
    if not session.compatibility(a,b)["allowed"] or a!=b: reasons.append("descriptor_mismatch")
    if a["mode"]!="natural" or b["mode"]!="natural": reasons.append("protected_mode")
    if any(d["balance"].get("boundaryMode")!="open" for d in (src,dst)): reasons.append("closed_boundary")
    c=next((c for c in src["world"]["creatures"] if c["uuid"]==uid),None)
    lineage=src["life"]["lineage"].get(uid)
    if not c or not lineage or lineage.get("death_at") is not None or lineage.get("removed_at") is not None:
        reasons.append("subject_unavailable")
    else:
        species=c["spec"]["id"]
        for desc,data in ((a,src),(b,dst)):
            biome=query({"op":"ocean_biome","biomeId":desc["biome"]})["biome"]
            if not biome["runtime"]["ready"] or species not in set(biome["seedPopulation"])|set(biome["availableSpecies"])|set(biome["visitorSpecies"]):
                reasons.append("habitat_incompatible")
            if species in data["world"].get("installed_specs",{}) or species in capacity.PROXY_STOCKS:
                reasons.append("unsupported_resource")
            e=data["ecology"]
            if not e.get("environment_enabled") or e["quality"]<50 or e["oxygen"]<45:
                reasons.append("water_conditions")
        if c.get("protected") or c.get("favorite") or c.get("companion_name") or c.get("stage")!="adult" or c.get("health",0)<75 or c.get("energy",0)<50 or c.get("satiety",0)<60 or c.get("brooding") or c.get("partner_uuid") or c.get("parents") or lineage.get("parents") or lineage.get("children"):
            reasons.append("subject_protected_or_dependent")
        if any(uid in p.get("parents",[]) or uid in (p.get("a"),p.get("b"),p.get("carrier")) for p in src["life"]["pairs"]+src["life"]["broods"]):
            reasons.append("active_reproduction")
        if any(uid in (s.get("owner"),s.get("source")) for s in src["territory"]["sites"]):
            reasons.append("active_territory")
    if uid in dst["life"]["lineage"] or any(c["uuid"]==uid for c in dst["world"]["creatures"]):
        reasons.append("destination_identity_conflict")
    reserved=sum(runtime.whole(p["count"],1,capacity.RELEASE_RESIDENTS) for p in dst["life"]["pairs"]+dst["life"]["broods"])
    if not capacity.admits(len(dst["world"]["creatures"]),reserved,len(dst["life"]["lineage"])):
        reasons.append("destination_capacity")
    if int(dst["world"]["next_id"])>=2147483646:
        reasons.append("destination_id_exhausted")
    return {"version":1,"sourceRevision":source_sid,"targetRevision":target_sid,
            "candidate":not reasons,"reasons":sorted(set(reasons)),
            "migrationAllowed":False,"ecologyWrites":False}
