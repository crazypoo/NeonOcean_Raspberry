"""Read-only projection of committed aquarium state for the shared peer.
No population, archive, resource or world mutation. Missing evidence closes sharing."""
import hashlib
import json
import math
import time
from pathlib import Path
from .worlds import Worlds
from .world_store import WorldStore
from .neonpack import ENGINE
from . import shared_session as session, shared_projection as projection
from .capacity_contract import world_limit

CATALOGS=("ocean_catalog_v1.json","food_web_v1.json","creature_poses_v1.json")
MAX_CATALOG=4*1024*1024

def whole(value,low,high):
    if type(value) not in (int,float) or not math.isfinite(value) or not low<=value<=high or int(value)!=value:
        raise ValueError("shared runtime integer")
    return int(value)

def resource_digest(data,repo):
    # Hash actual bundled inputs and committed installed definitions; this is
    # a compatibility fingerprint, not a complete executable-build attestation.
    h=hashlib.sha256()
    for name in CATALOGS:
        path=Path(repo)/"godot"/"data"/name
        if not path.is_file() or path.stat().st_size>MAX_CATALOG:
            raise ValueError("shared catalog unavailable")
        raw=path.read_bytes()
        if len(raw)>MAX_CATALOG: raise ValueError("shared catalog size")
        h.update(name.encode()+b"\0"+hashlib.sha256(raw).digest())
    specs=data["world"]["installed_specs"]
    if not isinstance(specs,dict) or len(specs)>1000: raise ValueError("shared installed definitions")
    raw=json.dumps(specs,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    if len(raw)>MAX_CATALOG: raise ValueError("shared resource manifest size")
    h.update(hashlib.sha256(raw).digest())
    return h.hexdigest()

def project(snapshot,repo,now=None):
    now=time.time() if now is None else now
    if not isinstance(snapshot,dict) or not snapshot or snapshot.get("recovered") is not False or snapshot.get("snapshotId")!=snapshot.get("headSnapshotId"):
        raise ValueError("shared requires committed head")
    sid=whole(snapshot["snapshotId"],1,2**53-1)
    stamp=snapshot["savedAt"]
    if type(stamp) not in (int,float) or not math.isfinite(stamp) or not 0<=now-stamp<=120:
        raise ValueError("shared stale snapshot")
    data=snapshot["data"];cfg=data["bootstrap"]["config"];life=data["life"]
    from .shared_ledger_gate import require_inventory
    ledger=require_inventory(data)
    life_profile=whole(data["lifeProfileVersion"],1,65535)
    food_revision=whole(data["foodWebRevision"],1,65535)
    value=session.descriptor({"ocean":cfg["oceanId"],"biome":cfg["biomeId"],
        "engine":".".join(map(str,ENGINE))+"-l"+str(life_profile)+"-f"+str(food_revision),
        "ledger":ledger,"resourceDigest":resource_digest(data,repo),
        "mode":life["mode"],"clockRatio":whole(life["time_scale"],1,1000000000)})
    return sid,value

def active(master,repo,now=None,*,allow_v2=False,allow_settled=False):
    worlds=Worlds(master)
    before=worlds.context()
    if worlds.transitioning(): raise ValueError("shared world transitioning")
    from .shared_world_fence import require_unsealed, require_unreserved
    from . import shared_v2_store as v2, shared_independent_release as release
    root=worlds.world_root(before["worldId"])
    enrolled=v2.present(root)
    settled=allow_settled and release.present(root) and not enrolled
    if not settled and (not enrolled or not allow_v2): require_unsealed(root)
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        if enrolled and allow_v2:
            authority=v2.guard(root,store.db)
            if authority["worldId"]!=before["worldId"]: raise ValueError("shared v2 projection scope")
        elif settled:
            authority=release.guard(root,store.db)
            if authority.get("kind") not in ("resource_independent_release","birth_independent_release"):
                raise ValueError("shared observation requires settled resource or birth release")
        else: require_unreserved(store.db)
        snapshot=store.load()
        sid,value=project(snapshot,repo,now)
        # The persisted world profile is the authority for both admission and
        # the projection envelope. Do not let a peer process started with a
        # different NEONOCEAN_SCALE_POPULATION advertise a different ceiling.
        projection_capacity=world_limit(snapshot["data"])
        rows=projection.sample(snapshot['data'])
    finally: store.close()
    if worlds.transitioning() or worlds.context()!=before: raise ValueError("shared world changed")
    return {"scope":before,"snapshotId":sid,"descriptor":value,
            "projectionCapacity":projection_capacity,"projectionRows":rows}
