"""Cold storage for terminal V2 resource transactions.

Only the fenced WorldStore writer may move rows. Logical row IDs, original
canonical payload digests, signatures and sorted checkpoint projection never
change. All reads include cold rows, so compression cannot reopen a request.
No evidence is discarded; disk exhaustion remains a real operational limit.
"""
import json
import zlib
from . import shared_transaction as tx, shared_v2_capsule as cap
from . import shared_resource_journal as resource

TABLE="shared_resource_archive_v1"
ACTIVE_THRESHOLD=512
MAX_BATCH=128
MAX_RAW=cap.LIMIT*2


def present(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone() is not None


def unpack(payload):
    if not isinstance(payload,bytes) or not 1<=len(payload)<=MAX_RAW+1024:
        raise ValueError("resource archive compressed budget")
    try:
        decoder=zlib.decompressobj()
        raw=decoder.decompress(payload,MAX_RAW+1)
        if len(raw)>MAX_RAW or not decoder.eof or decoder.unconsumed_tail or decoder.unused_data:
            raise ValueError("resource archive decompressed budget or trailing data")
    except zlib.error as exc:
        raise ValueError("resource archive compression integrity") from exc
    return raw


def logical_rows(db,active_table):
    """Streaming logical rows in the original canonical ID order."""
    select="SELECT id,kind,subject,payload,digest,0 AS cold FROM "+active_table
    if present(db):
        select+=" UNION ALL SELECT id,kind,subject,payload,digest,1 AS cold FROM "+TABLE
    for id,kind,subject,payload,digest,cold in db.execute(select+" ORDER BY id"):
        yield id,kind,subject,unpack(payload) if cold else payload,digest,bool(cold)


def lookup(db,active_table,id):
    active=db.execute("SELECT payload,digest FROM "+active_table+" WHERE id=?",(id,)).fetchone()
    cold=db.execute("SELECT payload,digest FROM "+TABLE+" WHERE id=?",(id,)).fetchone() if present(db) else None
    if active is not None and cold is not None: raise ValueError("resource archive duplicate id")
    return active if cold is None else (unpack(cold[0]),cold[1])


def project(groups,id,kind,subject,raw):
    """Check cold storage topology even during digest-only hot-path guards.

    Raw payload hashes are bound to the retained external checkpoint. Full
    audits additionally revalidate the historical signatures.
    """
    value=json.loads(raw)
    if (kind not in resource.KINDS or tx.canonical(value)!=raw
            or set(value)!={"id","kind","subject","debit","receipt","pins"}
            or (value["id"],value["kind"],value["subject"])!=(id,kind,subject)):
        raise ValueError("resource archive row binding")
    body=value["debit"]["body"]
    offered=value["debit"] if kind=="resource_cancel" else body["offer"]
    request=offered["body"]["id"]
    if resource.event_id(kind,request)!=id or subject!="resource:"+id:
        raise ValueError("resource archive request binding")
    group=groups.setdefault(request,{})
    if kind in group: raise ValueError("resource archive duplicate role")
    group[kind]=(cap.hash_value(value["debit"]),cap.hash_value(value["pins"]))
    return request


def verify_closed(groups):
    resource.verify_groups(groups)
    for group in groups.values():
        if "resource_debit" in group and not ({"resource_settle","resource_refund"}&set(group)):
            raise ValueError("resource archive unresolved debit")


def active_counts(db,active_table):
    marks=",".join("?" for _ in resource.KINDS)
    counts=dict(db.execute("SELECT kind,COUNT(*) FROM "+active_table+" WHERE kind IN ("+marks+") GROUP BY kind",resource.KINDS))
    pending=counts.get("resource_debit",0)-counts.get("resource_settle",0)-counts.get("resource_refund",0)
    return sum(counts.values()),pending


def compact(db,active_table):
    """Move complete terminal groups atomically inside the existing save.

    No external checkpoint rewrite is needed: the logical projection is
    identical. A crash rolls back the representation with the snapshot.
    """
    if not db.in_transaction: raise ValueError("resource archive requires writer transaction")
    count,_=active_counts(db,active_table)
    if count<ACTIVE_THRESHOLD: return 0
    marks=",".join("?" for _ in resource.KINDS)
    groups={};rows={}
    for id,kind,subject,raw,digest in db.execute(
            "SELECT id,kind,subject,payload,digest FROM "+active_table+" WHERE kind IN ("+marks+") ORDER BY id",resource.KINDS):
        request=project(groups,id,kind,subject,raw)
        rows.setdefault(request,[]).append((id,kind,subject,raw,digest))
    resource.verify_groups(groups)
    selected=[]
    for request,group in sorted(groups.items()):
        if "resource_debit" in group and not ({"resource_settle","resource_refund"}&set(group)): continue
        if len(selected)+len(rows[request])>MAX_BATCH: break
        selected.extend(rows[request])
    if not selected: return 0
    verified={};auth=resource.enrollment(db)
    from .shared_v2_store import sha
    for id,kind,subject,raw,digest in selected:
        if len(raw)>MAX_RAW or sha(raw)!=digest: raise ValueError("resource archive source digest")
        resource.add_history(verified,json.loads(raw),auth)
    verify_closed(verified)
    db.execute("CREATE TABLE IF NOT EXISTS "+TABLE+"(id TEXT PRIMARY KEY,kind TEXT NOT NULL,subject TEXT NOT NULL UNIQUE,payload BLOB NOT NULL,digest TEXT NOT NULL)")
    for id,kind,subject,raw,digest in selected:
        packed=zlib.compress(raw,level=6)
        if unpack(packed)!=raw: raise ValueError("resource archive round trip")
        db.execute("INSERT INTO "+TABLE+" VALUES(?,?,?,?,?)",(id,kind,subject,packed,digest))
        deleted=db.execute("DELETE FROM "+active_table+" WHERE id=? AND digest=?",(id,digest))
        if deleted.rowcount!=1: raise ValueError("resource archive source changed")
    return len(selected)
