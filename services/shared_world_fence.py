"""Authoritative store maintenance reservation, NOT a distributed commit.

Only a stopped-world owner can reserve a known committed head. No export
receipt or migration is issued here. A local cancellation is safe solely
because this version never debits or credits any resident or resource.
"""
import hashlib
import json
import sqlite3

KEY="shared_maintenance_v1"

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

def require_unreserved(db,schema="main"):
    if read(db,schema) is not None:
        raise ValueError("shared maintenance reservation active; explicit offline cancellation required")

def require_startable(root):
    from pathlib import Path
    path=Path(root)/"world.sqlite3"
    if not path.exists(): return
    from contextlib import closing
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
        require_unreserved(db)

def reserve(store,intent,manifest,prepare,pins,local_owner,local_epoch):
    """Caller must own master and engine locks. Persists reservation only."""
    from . import shared_transaction as tx, shared_contract as wire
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
        old=read(store.db)
        if old is not None and old!=marker: raise ValueError("shared maintenance already reserved")
        store.db.execute("INSERT OR REPLACE INTO metadata VALUES(?,?)",(KEY,tx.canonical(marker).decode("ascii")))
    return marker

def cancel(store,txid):
    """Explicit local cancellation of a reservation with no applied effects."""
    from .shared_contract import hex64
    if not hex64(txid): raise ValueError("shared maintenance cancellation identity")
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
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
