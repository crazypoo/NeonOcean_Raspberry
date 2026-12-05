"""Authoritative store maintenance reservation, NOT a distributed commit.

Only a stopped-world owner can reserve a known committed head. No export
receipt or migration is issued here. A local cancellation is safe solely
because this version never debits or credits any resident or resource.
"""
import hashlib
import json
import sqlite3

KEY="shared_maintenance_v1"
SEAL="shared-ownership-seal-v1.json"
APPLY_TABLE="shared_offline_apply_v1"
MINERAL_TABLE="shared_mineral_escrow_v1"
BIRTH_TABLE="shared_birth_fenced_v1"
BIRTH_PEER_TABLE="shared_birth_fenced_peer_v1"
GESTATION_TABLE="shared_gestation_commit_v1"
NATIVE_GESTATION_TABLE="shared_native_gestation_candidate_v1"
GESTATION_PROGRESS_TABLE="shared_gestation_progress_v1"
BIRTH_OUTCOME_TABLE="shared_birth_outcome_v1"

def require_unsealed(root):
    from pathlib import Path
    path=Path(root)/SEAL
    if path.exists() or path.is_symlink():
        raise ValueError("shared ownership seal active; offline recovery required")
    from deployment.software_release import require_shared_external_clear
    require_shared_external_clear(root)

def read(db,schema="main"):
    if schema not in ("main","target"): raise ValueError("shared fence schema")
    if not db.execute("SELECT 1 FROM "+schema+".sqlite_master WHERE type='table' AND name='metadata'").fetchone():
        return None
    row=db.execute("SELECT value FROM "+schema+".metadata WHERE key=?",(KEY,)).fetchone()
    if row is None: return None
    from .shared_contract import hex64
    value=json.loads(row[0])
    if not isinstance(value,dict) or set(value)!={"version","id","head","digest","role","intentDigest"} or type(value["version"]) is not int or value["version"]!=1 or not all(hex64(value[k]) for k in ("id","digest","intentDigest")) or type(value["head"]) is not int or value["head"]<=0 or value["role"] not in ("source","target"):
        raise ValueError("invalid shared maintenance fence")
    return value

def require_no_birth(db,schema="main"):
    if schema not in ("main","target"): raise ValueError("shared fence schema")
    # Query each fixed table name separately.  Some read-only SQLite builds
    # materialize a multi-value IN expression in a temporary file, which can
    # fail even though the database itself is readable (for example in a
    # sandboxed restore preflight).  This remains fail-closed and performs no
    # write or schema mutation.
    tables=(BIRTH_TABLE,BIRTH_PEER_TABLE,GESTATION_TABLE,NATIVE_GESTATION_TABLE,GESTATION_PROGRESS_TABLE,BIRTH_OUTCOME_TABLE)
    if any(db.execute("SELECT 1 FROM "+schema+".sqlite_master WHERE name=? LIMIT 1",(table,)).fetchone() for table in tables):
        # A birth fence table is only ever created as part of a stage.
        # Empty/corrupt evidence must also block after seal loss.
        raise ValueError("shared birth reservation active; offline recovery required")

def require_no_apply(db,schema="main"):
    if schema not in ("main","target"): raise ValueError("shared fence schema")
    if any(db.execute("SELECT 1 FROM "+schema+".sqlite_master WHERE name=? LIMIT 1",(table,)).fetchone() for table in (APPLY_TABLE,MINERAL_TABLE)):
        raise ValueError("shared migration evidence active; offline recovery required")

def require_unreserved(db,schema="main"):
    require_no_birth(db,schema)
    require_no_apply(db,schema)
    if db.execute("SELECT 1 FROM "+schema+".sqlite_master WHERE name='shared_resident_escrow_v2'").fetchone():
        raise ValueError("shared v2 enrollment active; coordinated recovery required")
    if read(db,schema) is not None:
        raise ValueError("shared maintenance reservation active; explicit offline cancellation required")

def engine_guard(root,db):
    # Narrow exception for one-shot independent simulation only. All
    # administrative, migration, reset and OTA guards stay strict.
    from . import shared_independent_release as release, shared_v2_store as v2
    if v2.present(root):
        return v2.guard(root,db)
    if release.present(root):
        return release.guard(root,db)
    require_unsealed(root)
    require_unreserved(db)
    return None

def require_startable(root,*,independent_release=False):
    from pathlib import Path
    path=Path(root)/"world.sqlite3"
    if not path.exists():
        require_unsealed(root)
        return
    from contextlib import closing
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
        if independent_release:
            return engine_guard(root,db)
        else:
            require_unsealed(root)
            require_unreserved(db)

def require_activation_ready(root):
    """Read-only preflight BEFORE renewing the maintenance activation epoch.

    An unresolved stage cannot be invalidated by a supervisor restart.
    A released world may have an exact pending save for _run_session to
    replay under its engine lock; no other mismatch is admitted here.
    """
    from pathlib import Path
    from contextlib import closing
    from . import shared_independent_release as release, shared_v2_store as v2
    path=Path(root)/"world.sqlite3"
    if v2.present(root) and path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
            db.execute("BEGIN")
            v2.guard(root,db,replay=True)
        return
    if not path.is_file():
        return require_startable(root)
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
        db.execute("BEGIN")
        if release.present(root):
            release.guard(root,db,replay=True)
            return
        if release.unpublished_terminal(root,db) is not None:
            # Activation may proceed to the engine-lock-owned recovery.
            # No publication or world mutation occurs in this preflight.
            return
    return require_startable(root)

def reserve(store,intent,manifest,prepare,pins,local_owner,local_epoch):
    """Caller must own master and engine locks. Persists reservation only."""
    from . import shared_transaction as tx, shared_contract as wire
    require_unsealed(store.root)
    value=tx.intent(intent)
    role="source" if local_owner==value["source"] else "target" if local_owner==value["target"] else None
    if role is None or not wire.hex64(local_epoch) or value[role+"Epoch"]!=local_epoch:
        raise ValueError("shared maintenance activation mismatch")
    tx.verify(value,"prepare",prepare,pins)
    if not isinstance(manifest,dict) or hashlib.sha256(tx.canonical(manifest)).hexdigest()!=value["payloadDigest"] or not wire.hex64(manifest.get(role+"Before")):
        raise ValueError("shared maintenance manifest binding")
    head=value[role+"Revision"]
    marker={"version":1,"id":value["id"],"head":head,"digest":manifest[role+"Before"],
            "role":role,"intentDigest":tx.digest(value)}
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
        current=store.load()
        if not current or current["snapshotId"]!=head or current["headSnapshotId"]!=head or current.get("recovered") is not False:
            raise ValueError("shared maintenance head changed")
        raw,digest=store.db.execute("SELECT payload,digest FROM snapshots WHERE id=?",(head,)).fetchone()
        if hashlib.sha256(raw).hexdigest()!=digest or digest!=marker["digest"]:
            raise ValueError("shared maintenance digest changed")
        require_no_birth(store.db)
        require_no_apply(store.db)
        old=read(store.db)
        if old is not None and old!=marker: raise ValueError("shared maintenance already reserved")
        store.db.execute("INSERT OR REPLACE INTO metadata VALUES(?,?)",(KEY,tx.canonical(marker).decode("ascii")))
    return marker

def cancel(store,txid):
    """Explicit local cancellation of a reservation with no applied effects."""
    from .shared_contract import hex64
    if not hex64(txid): raise ValueError("shared maintenance cancellation identity")
    require_unsealed(store.root)
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
        require_no_birth(store.db)
        require_no_apply(store.db)
        marker=read(store.db)
        if marker is None: return False
        if marker["id"]!=txid: raise ValueError("shared maintenance cancellation mismatch")
        current=store.load()
        if not current or current["snapshotId"]!=marker["head"] or current["headSnapshotId"]!=marker["head"]:
            raise ValueError("shared maintenance head changed; retain fence")
        raw,digest=store.db.execute("SELECT payload,digest FROM snapshots WHERE id=?",(marker["head"],)).fetchone()
        if hashlib.sha256(raw).hexdigest()!=digest or digest!=marker["digest"]:
            raise ValueError("shared maintenance digest changed; retain fence")
        store.db.execute("DELETE FROM metadata WHERE key=?",(KEY,))
    return True


def maintenance_epoch(scope,owner):
    """Separate offline maintenance epoch; never reuse a render-session nonce."""
    from .shared_contract import hex64
    from .shared_transaction import canonical
    if not hex64(owner) or not isinstance(scope,dict) or set(scope)!={"worldId","worldEpoch"} or not isinstance(scope["worldId"],str) or type(scope["worldEpoch"]) is not int or scope["worldEpoch"]<0:
        raise ValueError("shared maintenance scope")
    return hashlib.sha256(b"NeonOcean-Maintenance-V1\n"+canonical({"scope":scope,"owner":owner})).hexdigest()

def with_stopped_active(master,operation):
    """Offline local owner API. Both existing locks are held during operation.
    Never use this callback from the network or an active engine.
    """
    import fcntl
    import os
    from pathlib import Path
    from .worlds import Worlds
    from .world_store import WorldStore
    root=Path(master)
    release=Path(os.getenv("NEONOCEAN_RELEASE_ROOT") or Path.home()/".local/share/neonocean-release")
    if (release/"trial.json").exists(): raise ValueError("shared maintenance forbidden during software trial")
    if not (root/"world.sqlite3").exists() and not (root/"worlds-v1.json").exists():
        raise ValueError("shared maintenance requires existing world master")
    with (root/"supervisor.lock").open("a") as master_lock:
        fcntl.flock(master_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        worlds=Worlds(root)
        with worlds.locked():
            if worlds.transitioning(): raise ValueError("shared world transitioning")
            scope=worlds.context()
            world=worlds.world_root(scope["worldId"])
            if not (world/"world.sqlite3").is_file(): raise ValueError("shared world missing")
            with (world/"engine.lock").open("a") as engine_lock:
                fcntl.flock(engine_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                store=WorldStore(world)
                try: return operation(store,scope)
                finally: store.close()

def reserve_active(master,intent,manifest,prepare,pins,local_owner):
    return with_stopped_active(master,lambda store,scope:reserve(
        store,intent,manifest,prepare,pins,local_owner,maintenance_epoch(scope,local_owner)))

def cancel_active(master,txid):
    return with_stopped_active(master,lambda store,scope:cancel(store,txid))
