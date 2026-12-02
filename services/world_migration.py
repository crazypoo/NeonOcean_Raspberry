"""Explicit, offline, same-device migration of a single independent founder.

Both engines and supervisor must be stopped. SQLite rollback-journal super-journal
commits both world databases atomically on one filesystem. Optional seasonal
scheduling uses the same quiescent transaction and a durable arrival fence.
"""
from . import capacity_contract as capacity
import argparse
import fcntl
import hashlib
import json
import math
import sqlite3
import time
import uuid
from contextlib import ExitStack
from pathlib import Path
from copy import deepcopy
from .worlds import Worlds
from .world_store import validate, RETAIN
from . import background_events, snapshot_delta, cognition_contract, adaptation_contract, observe_migration
from .neonpack import strict_json
from .bootstrap import valid_request_id
from .ocean_catalog import query

# Gameplay routes, not tracked individual animal migration corridors.
ROUTES={
    "blue_whale": (("atlantic_shelf","southern_open"),),
    "humpback_whale": (("atlantic_shelf","southern_open"),("atlantic_shelf","southern_shelf")),
    "orca": (("atlantic_shelf","arctic_shelf"),("pacific_kelp","arctic_shelf"),("atlantic_shelf","southern_open")),
}
THERMAL={"blue_whale":(-2,27),"humpback_whale":(-2,28),"orca":(-2,28)}

def route_allowed(species,source,target):
    return any({source,target}==set(pair) for pair in ROUTES.get(species,()))

def config(data):
    return data.get("bootstrap",{}).get("config",{})

def profile(biome):
    return query({"op":"ocean_biome","biomeId":biome})["biome"]

def return_tombstone(row,previous,source_id,target_id):
    return (isinstance(previous,dict) and previous.get("removed_at") is not None
            and previous.get("death_at") is None and not previous.get("parents")
            and not previous.get("children") and previous.get("migration_to")==source_id
            and row.get("migration_from")==target_id
            and previous.get("species_id")==row.get("species_id")
            and previous.get("species_id") is not None)

def eligible(a,b,uid,source_id=None,target_id=None):
    ca,cb=config(a),config(b)
    if not ca or not cb or ca["oceanId"]==cb["oceanId"]:
        raise ValueError("cross-ocean regional worlds required")
    src,dst=profile(ca["biomeId"]),profile(cb["biomeId"])
    if not src["runtime"]["surfaceAccess"] or not dst["runtime"]["surfaceAccess"]:
        raise ValueError("surface route required")
    if a["life"]["mode"]!="natural" or b["life"]["mode"]!="natural" or not a.get("regionalEnvironment",{}).get("migrationWindow"):
        raise ValueError("natural mode and source seasonal migration window required")
    # Explicit modern boundaries must permit animal exchange in both directions.
    # Older snapshots without a boundary retain the existing offline contract.
    for data in (a,b):
        boundary=data.get("balance",{}).get("boundaryMode")
        if boundary is not None and boundary!="open":
            raise ValueError("animal migration requires open boundaries")
    c=next((c for c in a["world"]["creatures"] if c["uuid"]==uid),None)
    row=a["life"]["lineage"].get(uid)
    if c is None or not row or row.get("death_at") is not None or row.get("removed_at") is not None:
        raise ValueError("individual unavailable")
    sid=c["spec"]["id"]
    if not route_allowed(sid,ca["biomeId"],cb["biomeId"]):
        raise ValueError("unconfigured migration route")
    for p in (src,dst):
        if sid not in set(p["seedPopulation"])|set(p["availableSpecies"])|set(p["visitorSpecies"]):
            raise ValueError("species outside habitat")
    lo,hi=THERMAL[sid]
    for data in (a,b):
        e=data["ecology"]
        if not lo<=e["temperature"]<=hi or e["quality"]<50 or e["oxygen"]<45 or not e["environment_enabled"]:
            raise ValueError("water conditions unsuitable")
    if c.get("protected") or c.get("favorite") or c.get("companion_name") or c.get("stage")!="adult" or c.get("health",0)<75 or c.get("energy",0)<50 or c.get("satiety",0)<60 or c.get("brooding") or c.get("partner_uuid") or c.get("parents") or row.get("parents") or row.get("children"):
        raise ValueError("only healthy independent unprotected adult founders")
    if any(uid in p.get("parents",[]) or uid in (p.get("a"),p.get("b"),p.get("carrier")) for p in a["life"]["pairs"]+a["life"]["broods"]):
        raise ValueError("active reproductive reservation")
    if any(uid in (s.get("owner"),s.get("source")) for s in a["territory"]["sites"]):
        raise ValueError("active territory")
    previous=b["life"]["lineage"].get(uid)
    returning=previous is not None and source_id is not None and target_id is not None and return_tombstone(row,previous,source_id,target_id)
    if (uid in b["life"]["lineage"] and not returning) or any(c["uuid"]==uid for c in b["world"]["creatures"]):
        raise ValueError("destination identity already known")
    if sid in a["world"].get("installed_specs",{}) or sid in b["world"].get("installed_specs",{}):
        raise ValueError("custom resource overrides unsupported")
    reserved=sum(p["count"] for p in b["life"]["pairs"]+b["life"]["broods"])
    if not capacity.admits(len(b["world"]["creatures"]),int(reserved),len(b["life"]["lineage"]),lineage_increment=0 if returning else 1):
        raise ValueError("destination capacity")
    if int(b["world"]["next_id"])>=2147483646:
        raise ValueError("destination id exhausted")
    if any(int(x["world"].get("population_revision",0))>=2147483646 for x in (a,b)):
        raise ValueError("population revision exhausted")
    if a.get("lifeProfileVersion")!=b.get("lifeProfileVersion"):
        raise ValueError("life profile mismatch")
    for data in (a,b):
        if not isinstance(data.get("balance",{}).get("materialLedger"),dict):
            raise ValueError("material ledger required")
    return c,row

def migration_candidates(a,b,source_id,target_id):
    """Read-only route preview; the locked move transaction revalidates everything."""
    candidates=[]
    for c in a["world"]["creatures"]:
        try:
            eligible(a,b,c["uuid"],source_id,target_id)
            x,y=validate_body_index(a),validate_body_index(b)
            if (x is None)!=(y is None):
                continue
        except ValueError:
            continue
        candidates.append(c["uuid"])
    return sorted(candidates)

def validate_body_index(data):
    """Reject inconsistent derived mass before any offline world transfer."""
    balance=data["balance"]
    if "bodyShadowMasses" not in balance:
        if "bodyShadow" in balance or "bodyShadowCurrent" in balance:
            raise ValueError("incomplete structural ledger; save world with current engine")
        return None
    masses=balance["bodyShadowMasses"]
    creatures=data["world"]["creatures"]
    if not isinstance(masses,dict) or not isinstance(balance.get("bodyShadow"),dict):
        raise ValueError("invalid structural mass index")
    by_uid={c["uuid"]:c for c in creatures}
    if len(by_uid)!=len(creatures) or set(masses)!=set(by_uid):
        raise ValueError("structural mass index identity mismatch")
    def finite_mass(value,limit):
        return type(value) in (int,float) and 0<=value<=limit and math.isfinite(value)
    for uid,mass in masses.items():
        actual=by_uid[uid].get("structural_mass")
        if not finite_mass(mass,10000) or not finite_mass(actual,10000) or not math.isclose(mass,actual,rel_tol=1e-12,abs_tol=1e-8):
            raise ValueError("structural mass index value mismatch; save world with current engine")
    current=balance.get("bodyShadowCurrent")
    total=math.fsum(masses.values())
    if not finite_mass(current,1000000) or not math.isclose(current,total,rel_tol=1e-12,abs_tol=1e-8):
        raise ValueError("structural mass index total mismatch")
    return masses

def transform(a,b,uid,source_id,target_id):
    a,b=deepcopy(a),deepcopy(b)
    c,row=eligible(a,b,uid,source_id,target_id)
    return _transform_checked(a,b,uid,source_id,target_id,c,row)

def _transform_checked(a,b,uid,source_id,target_id,c,row):
    """Pure snapshot transformation after caller's eligibility gate.
    Inputs are private copies; no storage or network effects. Offline
    same-device move retains its existing eligibility and atomic commit path.
    """
    source_index,target_index=validate_body_index(a),validate_body_index(b)
    if (source_index is None)!=(target_index is None):
        raise ValueError("shadow model mismatch; save both worlds with current engine")
    moving=deepcopy(c)
    # Keep UUID, age, genome, health, digestion and parasite load. Only local
    # render ID, position and local-clock timestamps are rebased.
    for k in ("cooldown_until","last_life_event"):
        if k in moving: moving[k]=float(moving[k])-a["life"]["clock"]+b["life"]["clock"]
    if moving.get("reproductive_ready_at",0)>0:
        moving["reproductive_ready_at"]=max(0,float(moving["reproductive_ready_at"])-a["life"]["clock"])+b["life"]["clock"]
    if moving.get("next_excretion",0)>0:
        moving["next_excretion"]=max(0,float(moving["next_excretion"])-a["ecology"]["clock"])+b["ecology"]["clock"]
    for k in ("last_expression","last_action"):
        if k in moving: moving[k]=float(moving[k])-a["world"]["elapsed"]+b["world"]["elapsed"]
    moving["id"]=int(b["world"]["next_id"])
    b["world"]["next_id"]=moving["id"]+1
    moving["pos"]={"$vec2":[640.0,(float(moving["spec"]["min_y"])+float(moving["spec"]["max_y"]))/2]}
    moving["vel"]={"$vec2":[0.0,0.0]}
    moving["action"]="cruise"
    for data in (a,b):
        data["world"].get("observeDecisions",{}).pop(uid,None)
    moving["offscreen_dt"]=0.0
    # Cognition regions/ticks are world-local; never leave an orphan or import old receipts.
    cognition_contract.detach_migrant_memory(a,b,uid)
    adaptation_contract.detach_migrant(a,b,uid)
    a["world"]["creatures"]=[x for x in a["world"]["creatures"] if x["uuid"]!=uid]
    b["world"]["creatures"].append(moving)
    # Derived render metadata travels with this UUID; never retain stale source entries.
    visual=a["world"].get("visuals",{}).pop(uid,None)
    b["world"].get("visuals",{}).pop(uid,None)
    if isinstance(visual,dict):
        b["world"].setdefault("visuals",{})[uid]=visual
    a["world"].get("lifeSummaries",{}).pop(uid,None)
    b["world"].get("lifeSummaries",{}).pop(uid,None)
    b["life"]["lineage"][uid]=deepcopy(row)
    row["removed_at"]=a["life"]["clock"]
    row["migration_to"]=target_id
    incoming=b["life"]["lineage"][uid]
    incoming.pop("migration_to",None)
    incoming["migration_from"]=source_id
    incoming["removed_at"]=None
    incoming.pop("age_at_removal",None)
    # A returning founder becomes live again only in the receiving world.
    b["archiveCandidates"]=[x for x in b.get("archiveCandidates",[]) if x!=uid]
    # Purge transient source goals; other surviving creatures retain identity.
    # Transient hunt plans are reconstructed on the next engine restore.
    for k in ("hunt_targets","pack_targets","guard_targets"):
        a["ecology"][k]={}
    a["ecology"]["hunt_cooldown"].pop(uid,None)
    a["social"]["relations"]={k:v for k,v in a["social"]["relations"].items() if uid not in (v.get("a"),v.get("b"))}
    a["territory"]["contests"]={k:v for k,v in a["territory"]["contests"].items() if uid not in (v.get("owner"),v.get("challenger"))}
    for k in ("cooldowns","retreats"):
        a["territory"][k].pop(uid,None)
    for data in (a,b):
        data["world"]["population_revision"]=int(data["world"].get("population_revision",0))+1
        data["world"]["population_receipts"]={}
    # Transfer actual reserve mass, not new food. Per-world boundary fluxes
    # offset exactly across the two ledgers. Body mass is outside five pools.
    d,g=float(c.get("digest_mass",0)),float(c.get("gut_waste",0))
    if not all(math.isfinite(v) and v>=0 for v in (d,g)):
        raise ValueError("invalid reserve")
    for data,direction in ((a,"Out"),(b,"In")):
        m=data["balance"]["materialLedger"]
        m["digest"+direction]+=d
        m["gut"+direction]+=g
        m["externalOutput" if direction=="Out" else "externalInput"]+=d+g
    # Shadow accounting is optional in older saves. Where present, use
    # the actual captured individual mass and preserve all previous residuals.
    source_balance,target_balance=a["balance"],b["balance"]
    source_masses=source_balance.get("bodyShadowMasses")
    target_masses=target_balance.get("bodyShadowMasses")
    if source_masses is not None or target_masses is not None:
        if not isinstance(source_masses,dict) or not isinstance(target_masses,dict):
            raise ValueError("shadow model mismatch; save both worlds with current engine")
        mass=source_masses.pop(uid,None)
        if type(mass) not in (float,int) or not math.isfinite(mass) or mass<0 or uid in target_masses:
            raise ValueError("invalid shadow migration mass")
        target_masses[uid]=mass
        for bal,field in ((source_balance,"emigration"),(target_balance,"immigration")):
            shadow=bal.get("bodyShadow")
            if not isinstance(shadow,dict):
                raise ValueError("shadow ledger missing")
            shadow[field]=float(shadow.get(field,0))+mass
            bal["bodyShadowCurrent"]=math.fsum(bal["bodyShadowMasses"].values())
        validate_body_index(a)
        validate_body_index(b)
    # These derived fields are rebuilt on the next engine capture, not reused after migration.
    for data in (a,b):
        data["balance"].pop("sixPoolShadow",None)
        data["balance"].pop("sixPoolGate",None)
        data["world"].pop("currentTrophicCandidates",None)
        data["world"].pop("currentInteractionCandidates",None)
    a["archiveCandidates"]=[x for x in a.get("archiveCandidates",[]) if x!=uid]
    return a,b

def move(root,source,target,uid,request_id):
    root=Path(root)
    with (root/"supervisor.lock").open("a") as supervisor:
        fcntl.flock(supervisor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return _move_locked(root,source,target,uid,request_id)

def _move_locked(root,source,target,uid,request_id,seasonal_window=None):
    """Private entry: caller owns master supervisor lock, no engines running."""
    automatic=uid is None
    if source==target or (not automatic and not valid_request_id(uid)) or not valid_request_id(request_id):
        raise ValueError("invalid transfer identity")
    if seasonal_window is not None and (not automatic or type(seasonal_window) is not int or seasonal_window<1):
        raise ValueError("invalid seasonal window")
    worlds=Worlds(root)
    with ExitStack() as stack:
        root=Path(root)
        stack.enter_context(worlds.locked())
        manifest=worlds.read()
        if manifest["pending"] or (manifest["last"] and manifest["last"]["state"]=="activating"):
            raise ValueError("world transition pending")
        if source not in manifest["worlds"] or target not in manifest["worlds"]:
            raise ValueError("unknown world")
        roots=[worlds.world_root(x) for x in (source,target)]
        for path in sorted(roots):
            lock=stack.enter_context((path/"engine.lock").open("a"))
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            from .shared_world_fence import require_unsealed
            require_unsealed(path)
        paths=[p/"world.sqlite3" for p in roots]
        if not all(p.is_file() for p in paths) or paths[0].stat().st_dev!=paths[1].stat().st_dev:
            raise ValueError("same filesystem durable worlds required")
        # Disable WAL on each closed engine DB before attaching. SQLite's
        # atomic multi-db commit is not guaranteed with WAL.
        for path in paths:
            with sqlite3.connect(path,timeout=5) as conn:
                if conn.execute("PRAGMA journal_mode=DELETE").fetchone()[0].lower()!="delete":
                    raise ValueError("rollback journal unavailable")
            conn.close()
        db=sqlite3.connect(paths[0],timeout=5)
        stack.callback(db.close)
        db.execute("ATTACH DATABASE ? AS target",(str(paths[1]),))
        for schema in ("main","target"):
            db.execute("PRAGMA "+schema+".synchronous=FULL")
            if db.execute("PRAGMA "+schema+".journal_mode").fetchone()[0].lower()!="delete":
                raise ValueError("rollback journal unavailable")
        receipt=None if automatic else json.dumps({"source":source,"target":target,"uuid":uid},sort_keys=True)
        key="migration:"+request_id
        with db:
            db.execute("BEGIN IMMEDIATE")
            from .shared_world_fence import require_unreserved
            for schema in ("main","target"): require_unreserved(db,schema)
            seen=[db.execute("SELECT value FROM "+s+".metadata WHERE key=?",(key,)).fetchone() for s in ("main","target")]
            if any(seen):
                if not all(seen) or seen[0]!=seen[1]:
                    raise ValueError("migration receipt conflict")
                if automatic:
                    saved=json.loads(seen[0][0])
                    if saved.get("source")!=source or saved.get("target")!=target or saved.get("selector")!="seasonal" or not valid_request_id(saved.get("uuid")):
                        raise ValueError("migration receipt conflict")
                    uid=saved["uuid"]
                elif seen!=[(receipt,),(receipt,)]:
                    raise ValueError("migration receipt conflict")
                return {"requestId":request_id,"state":"completed","uuid":uid}
            latest=[]
            for schema in ("main","target"):
                row=db.execute("SELECT id,payload,digest FROM "+schema+".snapshots ORDER BY id DESC LIMIT 1").fetchone()
                if not row or hashlib.sha256(row[1]).hexdigest()!=row[2]:
                    raise ValueError("latest snapshot invalid; no migration from fallback")
                data=strict_json(row[1])
                validate(data)
                latest.append(data)
            if seasonal_window is not None:
                regional=latest[0].get("regionalEnvironment",{})
                if regional.get("migrationWindow") is not True or regional.get("migrationWindows")!=seasonal_window:
                    raise ValueError("seasonal window changed")
                for data in latest:
                    if data.get("balance",{}).get("boundaryMode")!="open":
                        raise ValueError("scheduled migration requires explicitly open worlds")
                season_key="seasonal_migration:"+str(seasonal_window)
                if db.execute("SELECT 1 FROM main.metadata WHERE key=?",(season_key,)).fetchone():
                    return {"requestId":request_id,"state":"window_used","uuid":None}
            if automatic:
                # Do not reuse an archived identity, or invent a migrant when
                # no current resident qualifies. Prefer a return migrant, then
                # the most energetic healthy founder; stable UUID tie-break.
                candidates=set(migration_candidates(*latest,source,target))
                candidates={x for x in candidates if not db.execute("SELECT 1 FROM target.lineage_archive WHERE uuid=? LIMIT 1",(x,)).fetchone()}
                if seasonal_window is not None:
                    candidates={x for x in candidates if seasonal_residence_ready(db,x,seasonal_window)}
                if not candidates:
                    return {"requestId":request_id,"state":"no_candidate","uuid":None}
                residents={c["uuid"]:c for c in latest[0]["world"]["creatures"] if c["uuid"] in candidates}
                rows=latest[0]["life"]["lineage"]
                uid=min(candidates,key=lambda x:(rows[x].get("migration_from")!=target,-float(residents[x]["energy"]),x))
                receipt=json.dumps({"source":source,"target":target,"uuid":uid,"selector":"seasonal"},sort_keys=True)
            if db.execute("SELECT 1 FROM target.lineage_archive WHERE uuid=? LIMIT 1",(uid,)).fetchone():
                raise ValueError("destination archived identity already known")
            a,b=transform(*latest,uid,source,target)
            route_sids={}
            transfer_at=time.time()
            for schema,data in (("main",a),("target",b)):
                data.pop("commitJournal",None) # old engine checkpoint is not a migration delta
                payload=validate(data)
                recorded_at=transfer_at
                cur=db.execute("INSERT INTO "+schema+".snapshots(saved_at,payload,digest) VALUES(?,?,?)",(recorded_at,payload,hashlib.sha256(payload).hexdigest()))
                sid=cur.lastrowid
                route_sids[schema]=sid
                background_events.create(db,schema)
                background_events.append(db,data,sid,schema=schema)
                # A separate derived ownership receipt is atomic with BOTH
                # snapshots. Local movement never inserts into this ledger.
                db.execute("CREATE TABLE IF NOT EXISTS "+schema+".observe_migration_history(snapshot_id INTEGER NOT NULL,uid TEXT NOT NULL,direction TEXT NOT NULL,recorded_at REAL NOT NULL,life_clock REAL,reason TEXT NOT NULL,PRIMARY KEY(snapshot_id,uid))")
                db.execute("INSERT INTO "+schema+".observe_migration_history VALUES(?,?,?,?,?,?)",(sid,uid,"departure" if schema=="main" else "arrival",recorded_at,data["life"].get("clock"),"seasonal" if automatic else "manual"))
                db.execute("DELETE FROM "+schema+".observe_migration_history WHERE rowid IN (SELECT rowid FROM "+schema+".observe_migration_history ORDER BY snapshot_id DESC LIMIT -1 OFFSET 4096)")

                for k,v in (("last_snapshot",str(sid)),("migration_floor",str(sid)),(key,receipt)):
                    db.execute("INSERT OR REPLACE INTO "+schema+".metadata VALUES(?,?)",(k,v))
                db.execute("DELETE FROM "+schema+".snapshots WHERE id NOT IN (SELECT id FROM "+schema+".snapshots ORDER BY id DESC LIMIT ?)",(RETAIN,))
                snapshot_delta.prune(db,schema)
            observe_migration.transfer(db,uid,route_sids["main"],route_sids["target"],config(a)["biomeId"],config(b)["biomeId"],transfer_at,"seasonal" if automatic else "manual")
            if seasonal_window is not None:
                db.execute("INSERT INTO main.metadata VALUES(?,?)",(season_key,receipt))
                arrival_window=int(b.get("regionalEnvironment",{}).get("migrationWindows",0))
                db.execute("INSERT OR REPLACE INTO target.metadata VALUES(?,?)",("seasonal_arrival:"+uid,str(arrival_window)))
        return {"requestId":request_id,"state":"completed","uuid":uid}

def seasonal_residence_ready(db,uid,window,schema="main"):
    # An arrival cannot immediately depart during the destination's same
    # seasonal window. Older arrivals without metadata retain compatibility.
    row=db.execute("SELECT value FROM "+schema+".metadata WHERE key=?",("seasonal_arrival:"+uid,)).fetchone()
    return row is None or (row[0].isdigit() and int(row[0])<window)

def seasonal_preview(worlds):
    """Read-only live preflight; never holds an engine write lock or moves data."""
    manifest=worlds.read()
    if manifest.get("pending") or (manifest.get("last") or {}).get("state")=="activating":
        return None
    source=manifest["active"]
    snap=worlds.snapshot(source)
    a=snap.get("data",{})
    reg=a.get("regionalEnvironment",{})
    window=reg.get("migrationWindows")
    if snap.get("recovered") or reg.get("migrationWindow") is not True or type(window) not in (int,float) or window<1 or int(window)!=window or a.get("balance",{}).get("boundaryMode")!="open":
        return None
    window=int(window)
    path=worlds.world_root(source)/"world.sqlite3"
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=1) as db:
        used=db.execute("SELECT 1 FROM metadata WHERE key=?",("seasonal_migration:"+str(window),)).fetchone()
        ready={c["uuid"] for c in a["world"]["creatures"] if seasonal_residence_ready(db,c["uuid"],window)}
    db.close()
    if used or not ready:
        return None
    for target in sorted(manifest["worlds"]):
        if target==source:
            continue
        snap_b=worlds.snapshot(target)
        b=snap_b.get("data",{})
        if snap_b.get("recovered") or b.get("balance",{}).get("boundaryMode")!="open":
            continue
        if ready.intersection(migration_candidates(a,b,source,target)):
            return (source,window)
    return None

def seasonal_pass_locked(worlds):
    """One departure per active source migration window, at a quiescent boundary.

    The supervisor calls this only before launching an engine; callers must hold
    its master lock. Snapshot previews are advisory: _move_locked rechecks
    the latest durable snapshots, engine locks and window under the transaction.
    """
    manifest=worlds.read()
    if manifest.get("pending") or (manifest.get("last") or {}).get("state")=="activating":
        return {"state":"transition_pending"}
    source=manifest["active"]
    snap=worlds.snapshot(source)
    a=snap.get("data",{})
    reg=a.get("regionalEnvironment",{})
    window=reg.get("migrationWindows")
    if snap.get("recovered") or reg.get("migrationWindow") is not True or type(window) not in (int,float) or window<1 or int(window)!=window or a.get("balance",{}).get("boundaryMode")!="open":
        return {"state":"no_window"}
    window=int(window)
    # Do not move a companion from or to an archived or uninitialized world.
    for target in sorted(manifest["worlds"]):
        if target==source:
            continue
        b_snap=worlds.snapshot(target)
        b=b_snap.get("data",{})
        if b_snap.get("recovered") or b.get("balance",{}).get("boundaryMode")!="open" or not b:
            continue
        if not migration_candidates(a,b,source,target):
            continue
        request_id=str(uuid.uuid5(uuid.NAMESPACE_URL,"neonocean:seasonal:"+source+":"+target+":"+str(window)))
        result=_move_locked(worlds.root,source,target,None,request_id,seasonal_window=window)
        if result["state"]!="no_candidate":
            return dict(result,source=source,target=target,window=window)
    return {"state":"no_candidate"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True)
    p.add_argument("--source",required=True)
    p.add_argument("--target",required=True)
    selection=p.add_mutually_exclusive_group(required=True)
    selection.add_argument("--uuid")
    selection.add_argument("--auto",action="store_true",help="select one eligible resident within the offline transaction")
    p.add_argument("--request-id",required=True)
    p.add_argument("--confirm-stopped",action="store_true",required=True)
    args=p.parse_args()
    print(json.dumps(move(args.root,args.source,args.target,args.uuid,args.request_id)))
if __name__=="__main__":
    main()
