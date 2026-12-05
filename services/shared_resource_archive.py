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
RESIDENT_TABLE="shared_resident_archive_v1"
CONTACT_TABLE="shared_contact_archive_v1"
CONTACT_THRESHOLD=128
RESIDENT_KINDS=("export","import","refusal","refund")
RESIDENT_THRESHOLD=64
ACTIVE_THRESHOLD=512
MAX_BATCH=128
MAX_RAW=cap.LIMIT*2


def present(db,table=TABLE):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone() is not None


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
    if present(db,RESIDENT_TABLE):
        select+=" UNION ALL SELECT id,kind,subject,payload,digest,2 AS cold FROM "+RESIDENT_TABLE
    if present(db,CONTACT_TABLE):
        select+=" UNION ALL SELECT id,kind,subject,payload,digest,3 AS cold FROM "+CONTACT_TABLE
    for id,kind,subject,payload,digest,cold in db.execute(select+" ORDER BY id"):
        yield id,kind,subject,unpack(payload) if cold else payload,digest,cold


def lookup(db,active_table,id):
    active=db.execute("SELECT payload,digest FROM "+active_table+" WHERE id=?",(id,)).fetchone()
    cold=db.execute("SELECT payload,digest FROM "+TABLE+" WHERE id=?",(id,)).fetchone() if present(db) else None
    resident=db.execute("SELECT payload,digest FROM "+RESIDENT_TABLE+" WHERE id=?",(id,)).fetchone() if present(db,RESIDENT_TABLE) else None
    contact=db.execute("SELECT payload,digest FROM "+CONTACT_TABLE+" WHERE id=?",(id,)).fetchone() if present(db,CONTACT_TABLE) else None
    found=[row for row in (active,cold,resident,contact) if row is not None]
    if len(found)>1: raise ValueError("archive duplicate id")
    if not found: return None
    return active if active is not None else (unpack(found[0][0]),found[0][1])


def subject_payloads(db,active_table,subject):
    """Resident generation checks must include compressed predecessor rows."""
    from .shared_v2_store import sha
    rows=list(db.execute("SELECT payload,digest FROM "+active_table+" WHERE subject=?",(subject,)))
    if present(db,RESIDENT_TABLE):
        rows.extend((unpack(raw),digest) for raw,digest in db.execute(
            "SELECT payload,digest FROM "+RESIDENT_TABLE+" WHERE subject=?",(subject,)))
    for raw,digest in rows:
        if sha(raw)!=digest: raise ValueError("resident history digest")
        yield raw


def compact_residents(db,active_table,root):
    """Archive accepted/refused/returned arrivals and settled departures.
    
    A source departure without a matching durable receipt or refund remains
    active. Historical generations remain part of the same logical journal
    and are consulted for every return and anti-resurrection decision.
    """
    if not db.in_transaction: raise ValueError("resident archive requires writer transaction")
    from . import shared_v2_store as v2, shared_settlement as settlement
    marks=",".join("?" for _ in RESIDENT_KINDS)
    count=db.execute("SELECT COUNT(*) FROM "+active_table+" WHERE kind IN ("+marks+")",RESIDENT_KINDS).fetchone()[0]
    if count<RESIDENT_THRESHOLD: return 0
    selected=[]
    for id,kind,subject,raw,digest in db.execute("SELECT id,kind,subject,payload,digest FROM "+active_table+" WHERE kind IN ("+marks+") ORDER BY id",RESIDENT_KINDS):
        if len(raw)>MAX_RAW or v2.sha(raw)!=digest: raise ValueError("resident archive source digest")
        event=json.loads(raw)
        if tx.canonical(event)!=raw or (event["id"],event["kind"],event["subject"])!=(id,kind,subject):
            raise ValueError("resident archive row")
        if kind=="export":
            capsule=event["capsule"];offer=capsule["body"]["offer"]["body"]
            refund=v2.existing(db,v2.refund_id(capsule),"refund")
            if refund is not None:
                if refund["capsule"]!=capsule: raise ValueError("resident archive refund mismatch")
                v2.verify_terminal_event(refund)
            else:
                try: receipt=settlement.private_read(v2.directory(root)/("v2-delivery-"+id+".json"))
                except FileNotFoundError: continue
                if receipt.get("body")!={"version":2,"id":id,"capsuleDigest":cap.hash_value(capsule),"targetScope":offer["targetScope"]}:
                    raise ValueError("resident archive receipt binding")
        if kind in ("refund","refusal"): v2.verify_terminal_event(event)
        selected.append((id,kind,subject,raw,digest))
        if len(selected)>=MAX_BATCH: break
    if not selected: return 0
    db.execute("CREATE TABLE IF NOT EXISTS "+RESIDENT_TABLE+"(id TEXT PRIMARY KEY,kind TEXT NOT NULL,subject TEXT NOT NULL,payload BLOB NOT NULL,digest TEXT NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS shared_resident_archive_subject ON "+RESIDENT_TABLE+"(subject)")
    for id,kind,subject,raw,digest in selected:
        packed=zlib.compress(raw,level=6)
        if unpack(packed)!=raw: raise ValueError("resident archive round trip")
        db.execute("INSERT INTO "+RESIDENT_TABLE+" VALUES(?,?,?,?,?)",(id,kind,subject,packed,digest))
        if db.execute("DELETE FROM "+active_table+" WHERE id=? AND digest=?",(id,digest)).rowcount!=1:
            raise ValueError("resident archive source changed")
    return len(selected)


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


def compact_contacts(db,active_table,*,now=None):
    """Compress terminal records and long-expired unconfirmed attempts.
    Retirement is storage-only, never a remote result or energy refund.
    Logical IDs and digests are unchanged; late ACKs remain admissible.
    """
    if not db.in_transaction: raise ValueError("contact archive requires writer transaction")
    from . import shared_contact as contact
    from .shared_v2_store import sha
    marks=",".join("?" for _ in contact.KINDS)
    count=db.execute("SELECT COUNT(*) FROM "+active_table+" WHERE kind IN ("+marks+")",contact.KINDS).fetchone()[0]
    if count==0 or count<CONTACT_THRESHOLD and now is None: return 0
    groups={};rows={}
    for id,kind,subject,raw,digest in db.execute(
            "SELECT id,kind,subject,payload,digest FROM "+active_table+" WHERE kind IN ("+marks+") ORDER BY id",contact.KINDS):
        if len(raw)>MAX_RAW or sha(raw)!=digest: raise ValueError("contact archive source digest")
        value=json.loads(raw)
        if tx.canonical(value)!=raw: raise ValueError("contact archive canonical row")
        request=contact.project(groups,value,id,kind,subject)
        rows.setdefault(request,[]).append((id,kind,subject,raw,digest))
    # A newly received ACK may have its exact attempt in cold storage.
    selected=[];verified={}
    auth=resource.enrollment(db)
    for request,group in sorted(groups.items()):
        roles=set(group)
        if roles=={"contact_attempt"}:
            value=json.loads(rows[request][0][3]);d,b,_,_=contact.verify(value,auth)
            # V7 cannot receive a legacy contact ACK. Retire its live
            # slot after admission expires without inventing a miss,
            # refund or terminal receipt. The full signed attempt remains
            # addressable via archive.lookup for later share settlement.
            deadline=(contact.cooperative_action_deadline(d,b) if b["version"]==7
                      else max(b["expiresAt"],d["at"]+contact.CONTACT_TTL)+contact.OFFLINE_RETENTION)
            if now is None or now<deadline: continue
        elif roles=={"contact_ack"}:
            if not contact.cold_attempt(db,request): raise ValueError("contact cold ACK missing attempt")
            old=contact.existing(db,"contact_attempt",request)
            contact.verify(old,auth)
            contact.project(verified,old,old["id"],old["kind"],old["subject"])
        else:
            contact.verify_groups({request:group},closed=True)
            if count<CONTACT_THRESHOLD: continue
        if len(selected)+len(rows[request])>MAX_BATCH: break
        for row in rows[request]:
            id,kind,subject,raw,digest=row
            value=json.loads(raw)
            contact.verify(value,auth)
            contact.project(verified,value,id,kind,subject)
            selected.append(row)
    contact.verify_groups(verified,closed=True,allow_expired=True)
    if not selected: return 0
    db.execute("CREATE TABLE IF NOT EXISTS "+CONTACT_TABLE+"(id TEXT PRIMARY KEY,kind TEXT NOT NULL,subject TEXT NOT NULL UNIQUE,payload BLOB NOT NULL,digest TEXT NOT NULL)")
    for id,kind,subject,raw,digest in selected:
        packed=zlib.compress(raw,level=6)
        if unpack(packed)!=raw: raise ValueError("contact archive round trip")
        db.execute("INSERT INTO "+CONTACT_TABLE+" VALUES(?,?,?,?,?)",(id,kind,subject,packed,digest))
        if db.execute("DELETE FROM "+active_table+" WHERE id=? AND digest=?",(id,digest)).rowcount!=1:
            raise ValueError("contact archive source changed")
    return len(selected)
