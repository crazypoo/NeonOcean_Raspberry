"""Conservative offline combat admission; never a live attack or death permit.

An explicitly provisioned offline pair of pinned owners signs the same
candidate. Guest observation is not an ecological trust domain. The engine
must still verify physical contact, native combat, defense and health rules.
"""
import hashlib
import json
from pathlib import Path
from . import shared_runtime as runtime, shared_identity as keys
from .shared_contract import identity, hex64
from .shared_transaction import canonical, HEX128
from .shared_transfer_plan import hash_snapshot
from .shared_eligibility import UUID
from .world_store import validate
from .world_migration import validate_body_index
from .ocean_catalog import query
from .shared_stock_plan import number

# Deliberately exclude pack-required whales, juveniles and stock proxies.
PILOT = ("orca", "seal")


def preview(source, target, attacker, victim, repo, *, source_owner, target_owner,
            source_epoch, target_epoch, request_id, now=None):
    if not all(hex64(v) for v in (source_owner,target_owner,source_epoch,target_epoch,request_id)) or source_owner==target_owner:
        raise ValueError("shared combat owner or request")
    if not all(isinstance(v,str) and UUID.fullmatch(v) for v in (attacker,victim)) or attacker==victim:
        raise ValueError("shared combat subject")
    left,a=runtime.project(source,repo,now)
    right,b=runtime.project(target,repo,now)
    src,dst=source["data"],target["data"]
    validate(src);validate(dst)
    reasons=set()
    if a!=b: reasons.add("descriptor_mismatch")
    if a["mode"]!="natural" or b["mode"]!="natural": reasons.add("protected_mode")
    catalog=json.loads((Path(repo)/"godot/data/food_web_v1.json").read_bytes())
    if (catalog["revision"]!=src["foodWebRevision"] or catalog["revision"]!=dst["foodWebRevision"]
            or PILOT[1] not in catalog["diet"].get(PILOT[0],[])
            or catalog["feedingKind"].get(PILOT[0])!="predation"):
        reasons.add("food_web_mismatch")
    for d,desc,other,uid,species in ((src,a,dst,attacker,PILOT[0]),(dst,b,src,victim,PILOT[1])):
        e=d["ecology"];life=d["life"]
        if (validate_body_index(d) is None or d["balance"].get("boundaryMode")!="open"
                or e.get("environment_enabled") is not True):
            reasons.add("closed_or_unverified_boundary")
        if e.get("predation_enabled") is not True:
            reasons.add("predation_disabled")
        biome=query({"op":"ocean_biome","biomeId":desc["biome"]})["biome"]
        if (not biome["runtime"]["ready"] or not biome["runtime"]["surfaceAccess"]
                or species not in catalog["regions"].get(desc["biome"],[])):
            reasons.add("habitat_incompatible")
        if number(e["quality"],100)<50 or number(e["oxygen"],100)<45:
            reasons.add("water_conditions")
        residents=[c for c in d["world"]["creatures"] if c["uuid"]==uid]
        row=life["lineage"].get(uid)
        if len(residents)!=1 or not row or row.get("death_at") is not None or row.get("removed_at") is not None:
            reasons.add("subject_unavailable");continue
        c=residents[0]
        if any(x["uuid"]==uid for x in other["world"]["creatures"]):
            reasons.add("ownership_conflict")
        if c["spec"]["id"]!=species or row.get("species_id")!=species or species in d["world"]["installed_specs"]:
            reasons.add("species_not_in_pilot")
        if (c.get("stage")!="adult" or c.get("protected") is not False or c.get("favorite")
                or c.get("companion_name") or c.get("brooding") or c.get("partner_uuid")
                or c.get("parents") or row.get("parents") or row.get("children")
                or c.get("action") not in ("cruise","pursuit","escape")
                or number(c["health"],100)<50 or number(c["energy"],100)<30
                or number(c.get("combat_recover_until",0))>number(e["clock"])
                or uid in e["hunt_cooldown"]):
            reasons.add("subject_protected_or_unready")
        if any(uid in p.get("parents",[]) or uid in (p.get("a"),p.get("b"),p.get("carrier")) for p in life["pairs"]+life["broods"]):
            reasons.add("active_reproduction")
    body={"version":1,"kind":"shared_nonlethal_combat_preview","id":request_id,
          "source":source_owner,"target":target_owner,"sourceEpoch":source_epoch,"targetEpoch":target_epoch,
          "sourceRevision":left,"targetRevision":right,"sourceDigest":hash_snapshot(src),"targetDigest":hash_snapshot(dst),
          "attacker":attacker,"victim":victim,"species":list(PILOT),"lethal":False}
    return {"candidate":not reasons,"reasons":sorted(reasons),"body":body if not reasons else None,
            "attackAllowed":False,"deathAllowed":False,"ecologyWrites":False}


def transcript(body,owner):
    if owner not in (body["source"],body["target"]):
        raise ValueError("shared combat proof owner")
    return b"NeonOcean-SHARED-COMBAT-PREVIEW-V1\n"+owner.encode("ascii")+b"\n"+hashlib.sha256(canonical(body)).hexdigest().encode("ascii")


def verify_pair(source, target, attacker, victim, repo, proofs, pins, *, trusted_owners, **context):
    """Recompute the exact candidate before checking bilateral offline evidence."""
    result=preview(source,target,attacker,victim,repo,**context)
    if not result.get("candidate") or result.get("attackAllowed") is not False or result.get("ecologyWrites") is not False:
        raise ValueError("shared combat candidate required")
    body=result["body"]
    owners={body["source"],body["target"]}
    if len(owners)!=2 or set(proofs)!=owners or not owners<=set(trusted_owners):
        raise ValueError("shared combat explicit offline trust required")
    for owner in owners:
        pub=pins.get(owner);proof=proofs[owner]
        if (not isinstance(pub,bytes) or identity(pub)!=owner or not isinstance(proof,str)
                or not HEX128.fullmatch(proof) or not keys.verify(pub,transcript(body,owner),bytes.fromhex(proof))):
            raise ValueError("shared combat proof rejected")
    return {"bilateralEvidence":True,"attackAllowed":False,"deathAllowed":False,"ecologyWrites":False}
