"""One-shot disposable stopped-world release to independent simulation.

Preserve the seal, immutable outcome, and external quarantine permanently.
Only the current engine start/save path can use a verified release. No
network migration, second migration, reset, OTA or arbitrary restore.
"""
import hashlib
import json
import os
import tempfile
from pathlib import Path
from . import shared_offline_apply as offline, shared_world_fence as fence
from . import shared_migration_authority as authority, shared_identity as keys
from . import shared_settlement as settlement, shared_transaction as tx
from . import shared_contract as wire
from .world_store import validate

KEY="shared_independent_release_v1"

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
    if body["role"]=="source" and body["phase"]=="exported":
        uid=body["intent"]["subject"]
        if any(c["uuid"]==uid for c in data["world"]["creatures"]):
            raise ValueError("shared release exported resident cannot return")

def checkpoint_path(root):
    return location(root).with_name("head.json")

def checkpoint_value(envelope,head,digest):
    return {"version":1,"releaseDigest":hashlib.sha256(tx.canonical(envelope)).hexdigest(),
            "head":head,"digest":digest}

def advance_checkpoint(root,db,body,previous,next_head,digest):
    """Called last in the SQLite write transaction, before COMMIT.

    Publish the external revision first. A failed commit may quarantine
    the world, but can never make an older DB eligible again. This is
    owner-private rollback evidence, not a hardware monotonic counter.
    """
    envelope=settlement.private_read(location(root))
    if envelope["body"]!=body or type(next_head) is not int or next_head<=previous or not wire.hex64(digest):
        raise ValueError("shared release checkpoint transition")
    path=checkpoint_path(root)
    old=settlement.private_read(path)
    if old["head"]!=previous or old!=checkpoint_value(envelope,previous,old["digest"]):
        raise ValueError("shared release checkpoint conflict")
    value=checkpoint_value(envelope,next_head,digest)
    fd,name=tempfile.mkstemp(prefix=".head-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(tx.canonical(value));stream.flush();os.fsync(stream.fileno())
        os.replace(name,path)
        settlement.sync_dir(path.parent)
    finally:
        Path(name).unlink(missing_ok=True)

def guard(root,db):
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
        if set(body)!={"version","kind","intent","role","phase","head","digest","localPublic","peerPublic","localReceipt","peerReceipt","holdDigest"} or type(body["version"]) is not int or body["version"]!=1 or body["kind"]!="independent_release":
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
        pins={value[role]:pub,value[other]:peer}
        offline.verify(value,phase,body["localReceipt"],pins)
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
        if role=="target" and row[3]!=body["peerReceipt"]:
            raise ValueError("shared release database peer mismatch")
        anchor=db.execute("SELECT payload,digest FROM snapshots WHERE id=?",(body["head"],)).fetchone()
        if not anchor or anchor[1]!=body["digest"] or hashlib.sha256(anchor[0]).hexdigest()!=anchor[1]:
            raise ValueError("shared release retained snapshot missing")
        head=db.execute("SELECT id,payload,digest FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
        if not head or head[0]<body["head"] or hashlib.sha256(head[1]).hexdigest()!=head[2] or db.execute("SELECT value FROM metadata WHERE key='last_snapshot'").fetchone()!=(str(head[0]),):
            raise ValueError("shared release current head mismatch")
        checkpoint=settlement.private_read(checkpoint_path(root))
        if checkpoint!=checkpoint_value(envelope,head[0],head[2]):
            raise ValueError("shared release latest external head mismatch")
        data=json.loads(head[1])
        if validate(data)!=head[1]: raise ValueError("shared release current payload")
        no_resurrection(data,body)
        return body
    except (KeyError,TypeError,AttributeError,OSError) as exc:
        raise ValueError("shared release evidence missing or invalid") from exc

def release(master,id,key,pins,peer_receipt,*,confirm):
    """Issue the one-shot local permit only after both terminal receipts.
    A crash before external publication leaves the world quarantined.
    """
    offline.require_confirmation(confirm)
    def run(store,scope):
        if present(store.root):
            body=guard(store.root,store.db)
            if body["intent"]["id"]!=id or body["localPublic"]!=keys.public_key(key).hex() or body["peerReceipt"]!=peer_receipt:
                raise ValueError("shared release replay conflict")
            return body
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            value,m,data,role,row=offline.record(store,id,key,pins,scope)
            phase=row[4]
            remote_phase={("source","exported"):"imported",("target","imported"):"exported",
                          ("source","aborted"):"abort_acknowledged",("target","abort_acknowledged"):"aborted"}.get((role,phase))
            if remote_phase is None: raise ValueError("shared release requires terminal outcome")
            offline.verify(value,phase,row[5],pins)
            offline.verify(value,remote_phase,peer_receipt,pins)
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
            body={"version":1,"kind":"independent_release","intent":value,"role":role,
                  "phase":phase,"head":head,"digest":digest,"localPublic":keys.public_key(key).hex(),
                  "peerPublic":pins[value[other]].hex(),"localReceipt":row[5],"peerReceipt":peer_receipt,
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
