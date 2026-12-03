"""One-shot disposable stopped-world release to independent simulation.

Preserve the seal, immutable outcome, and external quarantine permanently.
Only the current engine start/save path can use a verified release. No
network migration, second migration, reset, OTA or arbitrary restore.
"""
import hashlib
import json
import os
import tempfile
import stat
import math
from pathlib import Path
from . import shared_offline_apply as offline, shared_world_fence as fence
from . import shared_migration_authority as authority, shared_identity as keys
from . import shared_settlement as settlement, shared_transaction as tx
from . import shared_contract as wire
from .world_store import validate, MAX_BYTES

KEY="shared_independent_release_v1"
IN_TRANSIT="independent_release_in_transit"

def location(root):
    from deployment.software_release import shared_external_fence
    return shared_external_fence(root).with_name("release.json")

def present(root):
    p=location(root)
    return p.exists() or p.is_symlink()

def signed_message(body):
    return b"NeonOcean-SHARED-MIGRATION-AUTHORITY-V1\n"+hashlib.sha256(tx.canonical(body)).hexdigest().encode("ascii")

def verify_envelope(envelope,pub):
    if not isinstance(envelope,dict) or set(envelope)!={"body","proof"}:
        raise ValueError("shared release envelope")
    proof=envelope["proof"]
    if not isinstance(proof,str) or not tx.HEX128.fullmatch(proof) or not keys.verify(pub,signed_message(envelope["body"]),bytes.fromhex(proof)):
        raise ValueError("shared release signature")
    return envelope["body"]

def no_resurrection(data,body):
    if body.get("kind")=="birth_independent_release":
        from . import shared_birth_release as birth
        birth.require_continuation(data,body)
        return
    if body.get("kind")=="resource_independent_release":
        from .shared_ledger_gate import require_inventory
        require_inventory(data)
        return
    if body["role"]=="source" and body["phase"]=="exported":
        uid=body["intent"]["subject"]
        if any(c["uuid"]==uid for c in data["world"]["creatures"]):
            raise ValueError("shared release exported resident cannot return")

def checkpoint_path(root):
    return location(root).with_name("head.json")

def checkpoint_value(envelope,head,digest):
    return {"version":1,"releaseDigest":hashlib.sha256(tx.canonical(envelope)).hexdigest(),
            "head":head,"digest":digest}

def atomic_private(path,raw):
    fd,name=tempfile.mkstemp(prefix=".head-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        os.replace(name,path)
        settlement.sync_dir(path.parent)
    finally:
        Path(name).unlink(missing_ok=True)

def pending_path(root):
    return location(root).with_name("pending-save.json")

def read_pending(root,checkpoint,envelope,head):
    """Read only the exact candidate committed to the retained checkpoint."""
    path=pending_path(root)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        st=os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>MAX_BYTES+8192:
            raise ValueError("shared release pending file")
        raw=stream.read(MAX_BYTES+8193)
    if len(raw)>MAX_BYTES+8192 or hashlib.sha256(raw).hexdigest()!=checkpoint.get("pendingDigest"):
        raise ValueError("shared release pending digest mismatch")
    value=json.loads(raw)
    if raw!=tx.canonical(value) or set(value)!={"version","previous","previousDigest","head","digest","releaseDigest","now","deltaAudit","data"} or value["version"]!=1:
        raise ValueError("shared release pending schema")
    if (type(value["previous"]) is not int or value["previous"]!=head[0] or value["previousDigest"]!=head[2]
            or type(value["head"]) is not int or value["head"]<=head[0]
            or any(value[k]!=checkpoint[k] for k in ("head","digest","releaseDigest"))
            or type(value["now"]) not in (float,int) or not math.isfinite(value["now"])
            or type(value["deltaAudit"]) is not bool
            or hashlib.sha256(validate(value["data"])).hexdigest()!=value["digest"]):
        raise ValueError("shared release pending transition mismatch")
    no_resurrection(value["data"],envelope["body"])
    return value

def checkpoint_matches(checkpoint,envelope,head,digest):
    base=checkpoint_value(envelope,head,digest)
    if checkpoint==base: return True
    return (set(checkpoint)==set(base)|{"pendingDigest"}
            and wire.hex64(checkpoint["pendingDigest"])
            and all(checkpoint[k]==v for k,v in base.items()))

def advance_checkpoint(root,db,body,previous,next_head,digest,raw,now,delta_audit):
    """Persist the exact candidate before advancing external authority."""
    envelope=settlement.private_read(location(root))
    if envelope["body"]!=body or type(next_head) is not int or next_head<=previous or not wire.hex64(digest):
        raise ValueError("shared release checkpoint transition")
    path=checkpoint_path(root)
    old=settlement.private_read(path)
    if not checkpoint_matches(old,envelope,previous,old["digest"]):
        raise ValueError("shared release checkpoint conflict")
    value=checkpoint_value(envelope,next_head,digest)
    candidate={"version":1,"previous":previous,"previousDigest":old["digest"],**{k:value[k] for k in ("head","digest","releaseDigest")},
               "now":now,"deltaAudit":delta_audit,"data":json.loads(raw)}
    encoded=tx.canonical(candidate)
    if len(encoded)>MAX_BYTES+8192 or hashlib.sha256(raw).hexdigest()!=digest:
        raise ValueError("shared release pending budget or digest")
    atomic_private(pending_path(root),encoded)
    value["pendingDigest"]=hashlib.sha256(encoded).hexdigest()
    atomic_private(path,tx.canonical(value))

def guard(root,db,*,replay=False):
    """Require retained independent release plus exact DB anchor and current head.
    Caller holds engine lock or the database write transaction."""
    root=Path(root)
    path=location(root)
    try:
        # Do not create missing authority directories during validation.
        if not path.parent.is_dir(): raise ValueError("shared release directory missing")
        keys.private_dir(path.parent)
        envelope=settlement.private_read(path)
        body=envelope["body"]
        if body.get("kind")=="birth_independent_release":
            from . import shared_birth_release as birth
            return birth.guard(root,db,envelope,replay=replay)
        if body.get("kind")=="resource_independent_release":
            from . import shared_resource_release as resource
            return resource.guard(root,db,envelope,replay=replay)
        if set(body)!={"version","kind","intent","role","phase","head","digest","localPublic","peerPublic","localReceipt","peerReceipt","holdDigest"} or type(body["version"]) is not int or body["version"]!=1 or body["kind"] not in ("independent_release",IN_TRANSIT):
            raise ValueError("shared release fields")
        value=tx.intent(body["intent"])
        role=body["role"]
        if role not in ("source","target"): raise ValueError("shared release role")
        other="target" if role=="source" else "source"
        pub=bytes.fromhex(body["localPublic"]);peer=bytes.fromhex(body["peerPublic"])
        if wire.identity(pub)!=value[role] or wire.identity(peer)!=value[other]:
            raise ValueError("shared release identity")
        verify_envelope(envelope,pub)
        hold=settlement.private_read(path.with_name("hold.json"))
        held=verify_envelope(hold,pub)
        seal=offline.seal_read(root)
        if held!={"version":1,"kind":"world_quarantine","worldPathDigest":path.parent.name.removeprefix(".neonocean-shared-quarantine-"),"seal":seal} or hashlib.sha256(tx.canonical(hold)).hexdigest()!=body["holdDigest"]:
            raise ValueError("shared release hold mismatch")
        if seal["id"]!=value["id"] or seal["owner"]!=value[role] or seal["intentDigest"]!=tx.digest(value):
            raise ValueError("shared release intent mismatch")
        phase=body["phase"]
        remote_phase={("source","exported"):"imported",("target","imported"):"exported",
                      ("source","aborted"):"abort_acknowledged",("target","abort_acknowledged"):"aborted"}.get((role,phase))
        if remote_phase is None: raise ValueError("shared release phase")
        if body["kind"]==IN_TRANSIT:
            if role!="source" or phase!="exported": raise ValueError("shared in-transit release role")
            remote_phase="prepared"
        pins={value[role]:pub,value[other]:peer}
        offline.verify(value,phase,body["localReceipt"],pins)
        if not (role=="source" and phase=="aborted" and body["peerReceipt"] is None):
            offline.verify(value,remote_phase,body["peerReceipt"],pins)
        if type(body["head"]) is not int or body["head"]<=0 or not wire.hex64(body["digest"]):
            raise ValueError("shared release anchor")
        if body["digest"]!=seal["after" if phase in ("exported","imported") else "digest"]:
            raise ValueError("shared release digest mismatch")
        fence.require_no_birth(db)
        marker=fence.read(db)
        if marker!={k:seal[k] for k in ("version","id","head","digest","role","intentDigest")}:
            raise ValueError("shared release maintenance evidence")
        if db.execute("SELECT value FROM metadata WHERE key=?",(KEY,)).fetchone()!=(tx.canonical(envelope).decode("ascii"),):
            raise ValueError("shared release database anchor missing")
        if db.execute("SELECT value FROM metadata WHERE key='migration_floor'").fetchone()!=(str(body["head"]),):
            raise ValueError("shared release floor mismatch")
        row=db.execute("SELECT phase,receipt,applied_head,peer_receipt FROM "+fence.APPLY_TABLE+" WHERE id=?",(value["id"],)).fetchone()
        if not row or row[0]!=phase or row[1]!=body["localReceipt"] or row[2]!=(body["head"] if phase in ("exported","imported") else None):
            raise ValueError("shared release database outcome mismatch")
        if (role=="target" or body["kind"]==IN_TRANSIT) and row[3]!=body["peerReceipt"]:
            raise ValueError("shared release database peer mismatch")
        anchor=db.execute("SELECT payload,digest FROM snapshots WHERE id=?",(body["head"],)).fetchone()
        if not anchor or anchor[1]!=body["digest"] or hashlib.sha256(anchor[0]).hexdigest()!=anchor[1]:
            raise ValueError("shared release retained snapshot missing")
        head=db.execute("SELECT id,payload,digest FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
        if not head or head[0]<body["head"] or hashlib.sha256(head[1]).hexdigest()!=head[2] or db.execute("SELECT value FROM metadata WHERE key='last_snapshot'").fetchone()!=(str(head[0]),):
            raise ValueError("shared release current head mismatch")
        data=json.loads(head[1])
        if validate(data)!=head[1]: raise ValueError("shared release current payload")
        no_resurrection(data,body)
        checkpoint=settlement.private_read(checkpoint_path(root))
        if not checkpoint_matches(checkpoint,envelope,head[0],head[2]):
            if not replay: raise ValueError("shared release latest external head mismatch")
            candidate=read_pending(root,checkpoint,envelope,head)
            if not checkpoint_matches(checkpoint,envelope,candidate["head"],candidate["digest"]):
                raise ValueError("shared release pending checkpoint mismatch")
            return body,candidate
        return (body,None) if replay else body
    except (KeyError,TypeError,AttributeError,OSError) as exc:
        raise ValueError("shared release evidence missing or invalid") from exc

def release(master,id,key,pins,peer_receipt,*,confirm,in_transit=False):
    """Issue a one-shot permit after matching terminal evidence.
    Source-only pre-debit abort needs no target acknowledgement: its
    immutable local abort decision prevents any valid export receipt.
    An explicitly opted-in exported source can resume with its exact
    durable export and target prepared proof; the migrant stays in transit.
    Every other phase requires both terminal receipts.
    A crash before external publication leaves the world quarantined.
    """
    offline.require_confirmation(confirm)
    if type(in_transit) is not bool or (in_transit and peer_receipt is not None):
        raise ValueError("shared in-transit release flag")
    def run(store,scope):
        if present(store.root):
            body=guard(store.root,store.db)
            if body.get("kind") in ("resource_independent_release","birth_independent_release") or body["intent"]["id"]!=id or body["localPublic"]!=keys.public_key(key).hex():
                raise ValueError("shared release replay conflict")
            if body["kind"]==IN_TRANSIT:
                if not in_transit and peer_receipt is not None:
                    record_delivery(store.root,body,peer_receipt)
                return body
            if in_transit: raise ValueError("shared release already issued")
            if body["peerReceipt"]!=peer_receipt:
                if body["role"]!="source" or body["phase"]!="aborted":
                    raise ValueError("shared release replay conflict")
                # A late target acknowledgement does not replace the signed
                # source permit or its latest-head checkpoint. An owner can
                # also re-read the source abort permit without resupplying it.
                if peer_receipt is not None:
                    offline.verify(body["intent"],"abort_acknowledged",peer_receipt,pins)
            return body
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            value,m,data,role,row=offline.record(store,id,key,pins,scope)
            phase=row[4]
            remote_phase={("source","exported"):"imported",("target","imported"):"exported",
                          ("source","aborted"):"abort_acknowledged",("target","abort_acknowledged"):"aborted"}.get((role,phase))
            if remote_phase is None: raise ValueError("shared release requires terminal outcome")
            if in_transit:
                if role!="source" or phase!="exported": raise ValueError("shared in-transit release requires committed export")
                remote_phase="prepared"
                peer_receipt_for_body=row[7]
            else:
                peer_receipt_for_body=peer_receipt
            offline.verify(value,phase,row[5],pins)
            if not (role=="source" and phase=="aborted" and peer_receipt_for_body is None):
                offline.verify(value,remote_phase,peer_receipt_for_body,pins)
            if role=="target" and row[7]!=peer_receipt:
                raise ValueError("shared release peer receipt mismatch")
            authority.decision(master,value,key,row[3],pins,phase,row[7],create=False)
            current=store.load()
            applied=phase in ("exported","imported")
            head=row[6] if applied else value[role+"Revision"]
            digest=m[role+("After" if applied else "Before")]
            if applied: offline.require_floor(store,head)
            if not current or current["recovered"] or current["snapshotId"]!=head or current["headSnapshotId"]!=head or offline.planner.hash_snapshot(current["data"])!=digest:
                raise ValueError("shared release exact terminal head required")
            path=location(store.root)
            hold=settlement.private_read(path.with_name("hold.json"))
            other="target" if role=="source" else "source"
            body={"version":1,"kind":IN_TRANSIT if in_transit else "independent_release","intent":value,"role":role,
                  "phase":phase,"head":head,"digest":digest,"localPublic":keys.public_key(key).hex(),
                  "peerPublic":pins[value[other]].hex(),"localReceipt":row[5],"peerReceipt":peer_receipt_for_body,
                  "holdDigest":hashlib.sha256(tx.canonical(hold)).hexdigest()}
            no_resurrection(current["data"],body)
            envelope=authority._signed(body,key)
            encoded=tx.canonical(envelope).decode("ascii")
            old=store.db.execute("SELECT value FROM metadata WHERE key=?",(KEY,)).fetchone()
            if old is not None and old!=(encoded,): raise ValueError("shared release anchor conflict")
            store.db.execute("INSERT OR REPLACE INTO metadata VALUES(?,?)",(KEY,encoded))
            store.db.execute("INSERT OR REPLACE INTO metadata VALUES('migration_floor',?)",(str(head),))
        settlement.put_once(path.parent,"head.json",checkpoint_value(envelope,head,digest))
        settlement.put_once(path.parent,path.name,envelope)
        return guard(store.root,store.db)
    return fence.with_stopped_active(master,run)


def recover_pending(root):
    """Engine-lock owner only. Replay a retained exact candidate, never a rollback."""
    from .world_store import WorldStore
    if not present(root): return None
    store=WorldStore(root)
    try:
        body,candidate=guard(root,store.db,replay=True)
        if candidate is None: return None
        return store.save(candidate["data"],now=candidate["now"],expected_head=candidate["previous"],_shared_replay=True)
    finally: store.close()


def delivery_record(root,body):
    """Late delivery evidence never changes the release or current head."""
    if body["kind"]!=IN_TRANSIT: raise ValueError("shared delivery requires in-transit release")
    path=location(root).with_name("delivery.json")
    if not path.exists() and not path.is_symlink(): return None
    record=settlement.private_read(path)
    if not isinstance(record,dict) or set(record)!={"version","kind","releaseBodyDigest","receipt"} or type(record["version"]) is not int or record["version"]!=1:
        raise ValueError("shared delivery evidence shape")
    expected=delivery_value(body,record["receipt"])
    if record!=expected: raise ValueError("shared delivery evidence mismatch")
    return record

def delivery_value(body,receipt):
    value=body["intent"]
    pins={value["source"]:bytes.fromhex(body["localPublic"]),value["target"]:bytes.fromhex(body["peerPublic"])}
    offline.verify(value,"imported",receipt,pins)
    return {"version":1,"kind":"delivery_acknowledged","releaseBodyDigest":hashlib.sha256(tx.canonical(body)).hexdigest(),"receipt":receipt}

def record_delivery(root,body,receipt):
    # Caller has validated the retained release and current head. The only
    # new effect is an immutable, verified receipt outside the world DB.
    if body["kind"]!=IN_TRANSIT: raise ValueError("shared delivery requires in-transit release")
    return settlement.put_once(location(root).parent,"delivery.json",delivery_value(body,receipt))


def recover_terminal_release(master,id,key,pins,*,confirm,resume_in_transit=False):
    """Finish a locally committed terminal outcome without a fresh network read.

    A target already imported/abort-acknowledged has the verified source
    proof in the same SQLite transaction as its terminal receipt. A source
    with a committed release anchor has its original signed peer proof
    there even if external publication was interrupted. Never infer a
    terminal outcome from elapsed time or a prepared proof alone.
    """
    offline.require_confirmation(confirm)
    if type(resume_in_transit) is not bool:
        raise ValueError("shared terminal release recovery flag")
    def choose(store,scope):
        if present(store.root):
            body=guard(store.root,store.db)
            if body["intent"]["id"]!=id or body["localPublic"]!=keys.public_key(key).hex():
                raise ValueError("shared terminal release recovery scope")
            return None
        value,m,data,role,row=offline.record(store,id,key,pins,scope)
        phase=row[4]
        saved=store.db.execute("SELECT value FROM metadata WHERE key=?",(KEY,)).fetchone()
        if saved is not None:
            envelope=json.loads(saved[0])
            body=verify_envelope(envelope,keys.public_key(key))
            if (tx.canonical(envelope).decode("ascii")!=saved[0]
                    or body.get("intent")!=value or body.get("role")!=role
                    or body.get("phase")!=phase or body.get("localReceipt")!=row[5]
                    or body.get("kind") not in ("independent_release",IN_TRANSIT)):
                raise ValueError("shared retained release publication conflict")
            # release() reconstructs the whole envelope from current exact
            # terminal evidence and rejects any byte mismatch with the anchor.
            in_transit=body["kind"]==IN_TRANSIT
            return (None if in_transit else body["peerReceipt"],in_transit)
        if phase=="staged": return None
        if role=="target" and phase in ("imported","abort_acknowledged"):
            return row[7],False
        if role=="source" and phase=="aborted":
            return None,False
        if role=="source" and phase=="exported" and resume_in_transit:
            return None,True
        if phase=="exported" and role=="source":
            return None
        raise ValueError("shared terminal release recovery phase")
    choice=fence.with_stopped_active(master,choose)
    if choice is None: return None
    proof,in_transit=choice
    return release(master,id,key,pins,proof,confirm=confirm,in_transit=in_transit)


def unpublished_terminal(root,db):
    """Read-only preflight for an already committed, unpublished terminal permit."""
    if present(root):
        return None
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='metadata'").fetchone():
        return None
    row=db.execute("SELECT value FROM metadata WHERE key=?",(KEY,)).fetchone()
    if row is None:
        return None
    envelope=json.loads(row[0])
    if not isinstance(envelope,dict) or not isinstance(envelope.get("body"),dict):
        raise ValueError("shared unpublished permit")
    kind=envelope["body"].get("kind")
    if kind=="birth_independent_release":
        from . import shared_birth_release as birth
        body=birth.guard(root,db,envelope,publication=True)
    elif kind=="resource_independent_release":
        from . import shared_resource_release as resource
        body=resource.guard(root,db,envelope,publication=True)
    else:
        return None
    path=checkpoint_path(root)
    if path.exists() or path.is_symlink():
        if not checkpoint_matches(settlement.private_read(path),envelope,body["head"],body["digest"]):
            raise ValueError("shared unpublished terminal checkpoint conflict")
    return envelope


def publish_terminal(root,db,envelope):
    """Publish only an already committed permit. Caller owns the engine lock."""
    if present(root):
        if settlement.private_read(location(root))!=envelope:
            raise ValueError("shared terminal publication conflict")
        return guard(root,db)
    if unpublished_terminal(root,db)!=envelope:
        raise ValueError("shared terminal permit not committed")
    body=envelope["body"]
    path=location(root)
    settlement.put_once(path.parent,"head.json",checkpoint_value(envelope,body["head"],body["digest"]))
    # The full type-specific preflight checks the exact DB anchor, retained
    # settlement, and now the exact external checkpoint before publication.
    if unpublished_terminal(root,db)!=envelope:
        raise ValueError("shared terminal publication changed")
    settlement.put_once(path.parent,path.name,envelope)
    return guard(root,db)


def recover_terminal_publication(root):
    """Finish committed publication at startup; no new signature or transfer."""
    from .world_store import WorldStore
    root=Path(root)
    if present(root) or not (root/"world.sqlite3").is_file():
        return None
    reader=WorldStore(root,readonly=True)
    try:
        reader.db.execute("BEGIN")
        if unpublished_terminal(root,reader.db) is None:
            return None
    finally:
        reader.close()
    store=WorldStore(root)
    try:
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            envelope=unpublished_terminal(root,store.db)
            if envelope is None:
                return None
            return publish_terminal(root,store.db,envelope)
    finally:
        store.close()
