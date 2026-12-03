"""Experimental stopped-world executor. No production admission or network route.

Once staged, the world is quarantined by an external seal. There is
deliberately no unseal API in this milestone. Use disposable copies only.
"""
import hashlib
import json
import os
import stat
import time
from pathlib import Path
from . import shared_world_fence as fence, shared_transfer_plan as planner
from . import shared_transaction as tx, shared_identity as keys, shared_contract as wire
from . import background_events, snapshot_delta, observe_growth
from . import shared_migration_authority as authority
from .world_store import validate, RETAIN
from .neonpack import sync_dir

CONFIRM="DISPOSABLE_STOPPED_WORLD_ONLY"
TABLE=fence.APPLY_TABLE

def transcript(value,phase):
    if phase not in ("prepared","exported","imported","aborted","abort_acknowledged"): raise ValueError("official phase")
    return b"NeonOcean-SHARED-OFFLINE-APPLY-V1\n"+phase.encode("ascii")+b"\n"+tx.digest(value).encode("ascii")

def verify(value,phase,proof,pins):
    owner=value["source"] if phase in ("exported","aborted") else value["target"]
    pub=pins.get(owner)
    if not isinstance(pub,bytes) or wire.identity(pub)!=owner or not isinstance(proof,str) or not tx.HEX128.fullmatch(proof) or not keys.verify(pub,transcript(value,phase),bytes.fromhex(proof)):
        raise ValueError("official receipt rejected")

def sign(value,phase,key,pins):
    proof=keys.sign(key,transcript(value,phase)).hex()
    verify(value,phase,proof,pins)
    return proof

def seal_read(root):
    p=Path(root)/fence.SEAL
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>4096:
            raise ValueError("official seal invalid")
        raw=f.read(4097)
    value=json.loads(raw)
    if len(raw)>4096 or raw!=tx.canonical(value): raise ValueError("official seal invalid")
    return value

def seal_create(root,marker):
    p=Path(root)/fence.SEAL
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(tx.canonical(marker));f.flush();os.fsync(f.fileno())
    sync_dir(Path(root))
    # Even a partial write or crash leaves a blocking seal. Never delete it.

def require_confirmation(confirm):
    if confirm!=CONFIRM: raise ValueError("offline apply is disposable-world only")

def stage(master,source,target,value,prepare,pins,key,repo,*,confirm,now=None,timeout_seconds=120):
    require_confirmation(confirm)
    if type(timeout_seconds) is not int or not 10<=timeout_seconds<=600: raise ValueError("official timeout bounds")
    value=tx.intent(value);tx.verify(value,"prepare",prepare,pins)
    owner=wire.identity(keys.public_key(key))
    role="source" if owner==value["source"] else "target" if owner==value["target"] else None
    if role is None: raise ValueError("official owner")
    # Recompute both outputs locally; do not accept an arbitrary peer snapshot
    # as the intended local replacement.
    plan=planner.plan(source,target,value["subject"],repo,source_owner=value["source"],
        target_owner=value["target"],source_epoch=value["sourceEpoch"],target_epoch=value["targetEpoch"],
        request_id=value["id"],now=now)
    if not plan.get("candidate") or plan["intent"]!=value: raise ValueError("official plan mismatch")
    m=plan["manifest"];raw=validate(plan[role+"After"])
    def run(store,scope):
        if value[role+"Epoch"]!=fence.maintenance_epoch(scope,owner): raise ValueError("official activation mismatch")
        fence.require_no_birth(store.db)
        marker=fence.read(store.db)
        expected={"version":1,"id":value["id"],"head":value[role+"Revision"],"digest":m[role+"Before"],
                  "role":role,"intentDigest":tx.digest(value)}
        if marker!=expected: raise ValueError("official maintenance reservation required")
        seal={**expected,"owner":owner,"after":m[role+"After"]}
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            current=store.load()
            if not current or current["snapshotId"]!=expected["head"] or current["headSnapshotId"]!=expected["head"] or current["recovered"] or planner.hash_snapshot(current["data"])!=expected["digest"]:
                raise ValueError("official stage head changed")
            seal_path=Path(store.root)/fence.SEAL
            if seal_path.exists() or seal_path.is_symlink():
                if seal_read(store.root)!=seal:
                    raise ValueError("official stage seal conflict")
                # Retry only an already committed stage. A seal without its
                # row is indistinguishable from rollback of an applied world.
                # Keep it quarantined; never recreate the missing evidence.
                if not store.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone():
                    raise ValueError("official sealed stage missing; offline recovery required")
                if not store.db.execute("SELECT 1 FROM "+TABLE+" WHERE id=?",(value["id"],)).fetchone():
                    raise ValueError("official sealed stage missing; offline recovery required")
                saved_value,saved_manifest,saved_data,saved_role,row=record(store,value["id"],key,pins,scope)
                if saved_value!=value or saved_manifest!=m or validate(saved_data)!=raw or saved_role!=role or row[3]!=prepare or row[4]!="staged" or any(v is not None for v in row[5:8]):
                    raise ValueError("official stage replay conflict")
                if role=="target":
                    verify(value,"prepared",row[8],pins)
                elif row[8] is not None:
                    raise ValueError("official source prepared receipt conflict")
                if role=="source":
                    # A retry cannot extend an already published deadline.
                    if authority.deadline(master,value,key,prepare,pins) is None:
                        raise ValueError("official source deadline missing; manual abort only")
                if authority.pending(master,value,key,prepare,pins) is not None:
                    raise ValueError("shared migration authority already decided")
                return {"role":role,"state":"staged","prepared":row[8],"quarantined":True}
            # Seal first. A crash before SQLite commit blocks startup.
            # Never create another stage if orphaned database evidence exists.
            if store.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone() and store.db.execute("SELECT 1 FROM "+TABLE+" LIMIT 1").fetchone():
                raise ValueError("official stage evidence without seal")
            authority.claim(master,value,key,prepare,pins)
            if role=="source": authority.deadline(master,value,key,prepare,pins,create=True,seconds=timeout_seconds)
            authority.hold(store.root,seal,key,create=True)
            seal_create(store.root,seal)
            store.db.execute("CREATE TABLE IF NOT EXISTS "+TABLE+"(id TEXT PRIMARY KEY,intent BLOB NOT NULL,manifest BLOB NOT NULL,after_body BLOB NOT NULL,prepare TEXT NOT NULL,phase TEXT NOT NULL,receipt TEXT,applied_head INTEGER,peer_receipt TEXT,prepared_receipt TEXT)")
            receipt=sign(value,"prepared",key,pins) if role=="target" else None
            store.db.execute("INSERT INTO "+TABLE+" VALUES(?,?,?,?,?,'staged',NULL,NULL,NULL,?)",(value["id"],tx.canonical(value),tx.canonical(m),raw,prepare,receipt))
        return {"role":role,"state":"staged","prepared":receipt,"quarantined":True}
    return fence.with_stopped_active(master,run)

def record(store,id,key,pins,scope):
    if not wire.hex64(id): raise ValueError("official ID")
    fence.require_no_birth(store.db)
    seal=seal_read(store.root);marker=fence.read(store.db)
    if marker is None or seal.get("id")!=id or seal.get("owner")!=wire.identity(keys.public_key(key)):
        raise ValueError("official seal or identity missing")
    row=store.db.execute("SELECT intent,manifest,after_body,prepare,phase,receipt,applied_head,peer_receipt,prepared_receipt FROM "+TABLE+" WHERE id=?",(id,)).fetchone()
    if row is None: raise ValueError("official stage missing")
    value=tx.intent(json.loads(row[0]));m=json.loads(row[1]);data=json.loads(row[2])
    role=marker["role"];owner=seal["owner"]
    tx.verify(value,"prepare",row[3],pins)
    expected={"version":1,"id":id,"head":value[role+"Revision"],"digest":m[role+"Before"],
              "role":role,"intentDigest":tx.digest(value)}
    if value["id"]!=id or value[role]!=owner or value[role+"Epoch"]!=fence.maintenance_epoch(scope,owner) or marker!=expected or seal!={**expected,"owner":owner,"after":m[role+"After"]} or hashlib.sha256(tx.canonical(m)).hexdigest()!=value["payloadDigest"] or planner.hash_snapshot(data)!=m[role+"After"]:
        raise ValueError("official stage evidence mismatch")
    authority.hold(store.root,seal,key,create=False)
    return value,m,data,role,row

def require_floor(store,head):
    row=store.db.execute("SELECT value FROM metadata WHERE key='migration_floor'").fetchone()
    if type(head) is not int or head<=0 or row!=(str(head),):
        raise ValueError("official migration floor mismatch")

def released_terminal(store,value,role,row):
    """Read retained terminal result even after independent saves advance."""
    from . import shared_independent_release as release
    if not release.present(store.root): return None
    body=release.guard(store.root,store.db)
    if (body["intent"]!=value or body["role"]!=role or body["phase"]!=row[4]
            or body["localReceipt"]!=row[5]):
        raise ValueError("official released terminal evidence conflict")
    return body

def apply(master,id,key,pins,peer_receipt,*,confirm):
    require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            value,m,data,role,row=record(store,id,key,pins,scope)
            phase="exported" if role=="source" else "imported"
            verify(value,"prepared" if role=="source" else "exported",peer_receipt,pins)
            current=store.load()
            if row[4]==phase:
                verify(value,phase,row[5],pins)
                if row[7]!=peer_receipt: raise ValueError("official peer receipt conflict")
                authority.decision(master,value,key,row[3],pins,phase,peer_receipt,create=False)
                require_floor(store,row[6])
                if released_terminal(store,value,role,row) is not None:
                    return {"phase":phase,"receipt":row[5],"head":row[6],"quarantined":True}
                if not current or current["recovered"] or current["snapshotId"]!=row[6] or current["headSnapshotId"]!=row[6] or planner.hash_snapshot(current["data"])!=m[role+"After"]:
                    raise ValueError("official applied head mismatch")
                return {"phase":phase,"receipt":row[5],"head":row[6],"quarantined":True}
            if row[4]!="staged" or not current or current["recovered"] or current["snapshotId"]!=value[role+"Revision"] or current["headSnapshotId"]!=current["snapshotId"] or planner.hash_snapshot(current["data"])!=m[role+"Before"]:
                raise ValueError("official apply head mismatch")
            if role=="target": verify(value,"prepared",row[8],pins)
            raw=validate(data);digest=hashlib.sha256(raw).hexdigest()
            if digest!=m[role+"After"]: raise ValueError("official payload hash")
            if role=="source":
                retained=authority.pending(master,value,key,row[3],pins)
                expires=authority.deadline(master,value,key,row[3],pins)
                if retained is None and expires is None:
                    raise ValueError("official source deadline missing; manual abort only")
                if retained is None and time.time()>=expires:
                    raise ValueError("official source timeout; reconcile before export")
            # Persist the chosen outcome outside SQLite before the mutation.
            authority.decision(master,value,key,row[3],pins,phase,peer_receipt,create=True)
            # Mirror the established stopped-world migration writer. Receipt,
            # snapshot, history floor and derived history are one transaction.
            stamp=time.time()
            sid=store.db.execute("INSERT INTO snapshots(saved_at,payload,digest) VALUES(?,?,?)",(stamp,raw,digest)).lastrowid
            background_events.append(store.db,data,sid)
            observe_growth.append(store.db,data,sid,stamp)
            store.db.execute("CREATE TABLE IF NOT EXISTS observe_migration_history(snapshot_id INTEGER NOT NULL,uid TEXT NOT NULL,direction TEXT NOT NULL,recorded_at REAL NOT NULL,life_clock REAL,reason TEXT NOT NULL,PRIMARY KEY(snapshot_id,uid))")
            store.db.execute("INSERT INTO observe_migration_history VALUES(?,?,?,?,?,?)",(sid,value["subject"],"departure" if role=="source" else "arrival",stamp,data["life"].get("clock"),"shared_offline"))
            for k,v in (("last_snapshot",str(sid)),("migration_floor",str(sid))):
                store.db.execute("INSERT OR REPLACE INTO metadata VALUES(?,?)",(k,v))
            store.db.execute("DELETE FROM snapshots WHERE id NOT IN (SELECT id FROM snapshots ORDER BY id DESC LIMIT ?)",(RETAIN,))
            snapshot_delta.prune(store.db)
            receipt=sign(value,phase,key,pins)
            store.db.execute("UPDATE "+TABLE+" SET phase=?,receipt=?,applied_head=?,peer_receipt=? WHERE id=?",(phase,receipt,sid,peer_receipt,id))
            candidate=store.load()
            if candidate["snapshotId"]!=sid or candidate["headSnapshotId"]!=sid or candidate["recovered"] or planner.hash_snapshot(candidate["data"])!=digest:
                raise ValueError("official post-commit candidate invalid")
        return {"phase":phase,"receipt":receipt,"head":sid,"quarantined":True}
    return fence.with_stopped_active(master,run)


def inspect(master,id,key,pins,*,confirm):
    """Read/replay durable receipt evidence. Never changes stage or seal."""
    require_confirmation(confirm)
    def run(store,scope):
        value,m,data,role,row=record(store,id,key,pins,scope)
        current=store.load()
        phase=row[4]
        if role=="target": verify(value,"prepared",row[8],pins)
        if phase=="staged":
            expected=value[role+"Revision"];digest=m[role+"Before"]
            if row[5] is not None or row[6] is not None or row[7] is not None: raise ValueError("official staged receipt conflict")
        elif phase==("aborted" if role=="source" else "abort_acknowledged"):
            expected=value[role+"Revision"];digest=m[role+"Before"]
            verify(value,phase,row[5],pins)
            if row[6] is not None: raise ValueError("official aborted head conflict")
            if role=="target": verify(value,"aborted",row[7],pins)
            elif row[7] is not None: raise ValueError("official source abort receipt conflict")
        elif phase==("exported" if role=="source" else "imported"):
            expected=row[6];digest=m[role+"After"]
            require_floor(store,expected)
            verify(value,phase,row[5],pins)
            verify(value,"prepared" if role=="source" else "exported",row[7],pins)
        else: raise ValueError("official phase conflict")
        released=released_terminal(store,value,role,row) if phase!="staged" else None
        if released is None and (not current or current["recovered"] or current["snapshotId"]!=expected or current["headSnapshotId"]!=expected or planner.hash_snapshot(current["data"])!=digest):
            raise ValueError("official audit head mismatch")
        retained=authority.pending(master,value,key,row[3],pins)
        if phase!="staged" and retained!=phase:
            raise ValueError("shared migration authority missing or conflicting")
        return {"id":id,"role":role,"phase":phase,"head":expected,"prepared":row[8],
                "receipt":row[5],"peerReceipt":row[7],"quarantined":released is None,"retainedDecision":retained}
    return fence.with_stopped_active(master,run)


def settle(master,id,key,pins,authority_root,*,confirm,imported=None,acknowledgement=None):
    """Record final matching receipts outside the world DB, keep quarantine.

    Source receives target import receipt; target receives the source's
    final acknowledgement. A repeated call returns the same local record.
    No seal removal, restart permit, or network endpoint is exposed.
    """
    from . import shared_settlement as settlement
    require_confirmation(confirm)
    root=settlement.external_root(authority_root,master)
    def run(store,scope):
        value,m,data,role,row=record(store,id,key,pins,scope)
        phase="exported" if role=="source" else "imported"
        if row[4]!=phase: raise ValueError("official transfer not applied")
        require_floor(store,row[6])
        current=store.load()
        if not current or current["recovered"] or current["snapshotId"]!=row[6] or current["headSnapshotId"]!=row[6] or planner.hash_snapshot(current["data"])!=m[role+"After"]:
            raise ValueError("official settlement head mismatch")
        verify(value,phase,row[5],pins)
        verify(value,"prepared" if role=="source" else "exported",row[7],pins)
        authority.decision(master,value,key,row[3],pins,phase,row[7],create=False)
        if role=="source":
            if acknowledgement is not None: raise ValueError("official source settlement arguments")
            body=settlement.statement(value,row[5],imported)
            verify(value,"imported",imported,pins)
            proof=keys.sign(key,settlement.transcript(body)).hex()
        else:
            if imported is not None: raise ValueError("official target settlement arguments")
            verify(value,"prepared",row[8],pins)
            body=settlement.statement(value,row[7],row[5])
            proof=acknowledgement
        entry=settlement.append(root,key,body,proof,pins,row[6],m[role+"After"])
        return {"id":id,"role":role,"settledEvidence":True,"sequence":entry["sequence"],
                "acknowledgement":proof,"quarantined":True,"resumeAllowed":False}
    return fence.with_stopped_active(master,run)


def abort(master,id,key,pins,*,confirm,source_abort=None):
    """Terminal cancellation before any local transfer effect.

    Source signs only while its authoritative head is still staged. Target
    can cancel only with that source receipt. Both persist the terminal
    decision atomically and keep their seals. An abort is NOT permission
    to restore an old DB or resume an engine; rollback-safe release is
    deliberately separate.
    """
    require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            value,m,data,role,row=record(store,id,key,pins,scope)
            phase="aborted" if role=="source" else "abort_acknowledged"
            if role=="target":
                verify(value,"prepared",row[8],pins)
                verify(value,"aborted",source_abort,pins)
            elif source_abort is not None or row[8] is not None:
                raise ValueError("official source abort arguments")
            if row[4] not in ("staged",phase):
                raise ValueError("official abort after ownership transfer forbidden")
            current=store.load()
            head=value[role+"Revision"]
            if row[4]==phase and released_terminal(store,value,role,row) is not None:
                verify(value,phase,row[5],pins)
                if row[7]!=source_abort: raise ValueError("official abort proof conflict")
                authority.decision(master,value,key,row[3],pins,phase,source_abort,create=False)
                return {"phase":phase,"receipt":row[5],"head":head,"quarantined":True,
                        "resumeAllowed":False,"ecologyWrites":False}
            if (not current or current["recovered"] or current["snapshotId"]!=head
                    or current["headSnapshotId"]!=head or planner.hash_snapshot(current["data"])!=m[role+"Before"]):
                raise ValueError("official abort head mismatch")
            if row[6] is not None:
                raise ValueError("official abort applied head conflict")
            if row[4]==phase:
                verify(value,phase,row[5],pins)
                if row[7]!=source_abort: raise ValueError("official abort proof conflict")
                authority.decision(master,value,key,row[3],pins,phase,source_abort,create=False)
                receipt=row[5]
            else:
                if row[5] is not None or row[7] is not None:
                    raise ValueError("official abort staged receipt conflict")
                authority.decision(master,value,key,row[3],pins,phase,source_abort,create=True)
                receipt=sign(value,phase,key,pins)
                store.db.execute("UPDATE "+TABLE+" SET phase=?,receipt=?,peer_receipt=? WHERE id=?",
                                 (phase,receipt,source_abort,id))
            return {"phase":phase,"receipt":receipt,"head":head,"quarantined":True,
                    "resumeAllowed":False,"ecologyWrites":False}
    return fence.with_stopped_active(master,run)


def reconcile(master,id,key,pins,*,confirm,peer_receipt=None):
    """One owner-side maintenance tick: replay retained decision or time out
    an undecided source. Target waits for authenticated source outcome.
    Never lets the guest observation service run this operation.
    """
    require_confirmation(confirm)
    def choose(store,scope):
        value,m,data,role,row=record(store,id,key,pins,scope)
        witness=authority.pending_evidence(master,value,key,row[3],pins)
        if witness is not None:
            if row[4] not in ("staged",witness["phase"]):
                raise ValueError("official reconcile decision conflict")
            if peer_receipt is not None and peer_receipt!=witness["peerProof"]:
                raise ValueError("official reconcile peer conflict")
            return role,witness["phase"],witness["peerProof"]
        if row[4]!="staged": raise ValueError("official reconcile missing witness")
        if role=="source":
            expires=authority.deadline(master,value,key,row[3],pins)
            if expires is not None and time.time()>=expires:
                return role,"aborted",None
            return role,"waiting",None
        if peer_receipt is not None:
            # A target may not choose an outcome on the basis of time alone.
            for remote_phase,phase in (("aborted","abort_acknowledged"),("exported","imported")):
                try: verify(value,remote_phase,peer_receipt,pins)
                except ValueError: continue
                return role,phase,peer_receipt
            raise ValueError("official reconcile receipt rejected")
        return role,"waiting",None
    role,phase,proof=fence.with_stopped_active(master,choose)
    # A competing caller can win between locks. The immutable decision
    # checked by apply/abort rejects any contradictory outcome.
    if phase in ("exported","imported"):
        return apply(master,id,key,pins,proof,confirm=confirm)
    if phase in ("aborted","abort_acknowledged"):
        return abort(master,id,key,pins,confirm=confirm,source_abort=proof)
    return {"phase":"waiting","role":role,"quarantined":True,"resumeAllowed":False}


def watch_source(master,id,key,pins,*,confirm,max_wait=600,resume_on_abort=False):
    """Explicit owner-side bounded timeout worker; no guest/network service.

    Releases all world/engine locks between polls. A failed or unavailable
    peer cannot cause a target-side cancellation. The source's persisted
    deadline, not this worker's wait budget, determines cancellation.
    """
    require_confirmation(confirm)
    if type(max_wait) is not int or not 0<=max_wait<=600 or type(resume_on_abort) is not bool:
        raise ValueError("official timeout watch budget")
    if inspect(master,id,key,pins,confirm=confirm)["role"]!="source":
        raise ValueError("official timeout watch source only")
    end=time.monotonic()+max_wait
    while True:
        result=reconcile(master,id,key,pins,confirm=confirm)
        if result["phase"]!="waiting":
            if result["phase"]=="aborted" and resume_on_abort:
                from . import shared_independent_release as independent
                independent.release(master,id,key,pins,None,confirm=confirm)
                return {**result,"quarantined":False,"resumeAllowed":True}
            return result
        remaining=end-time.monotonic()
        if remaining<=0: return result
        time.sleep(min(1,remaining))

def main():
    import argparse
    p=argparse.ArgumentParser(description="Explicit disposable stopped-world source timeout worker")
    p.add_argument("--master",type=Path,required=True)
    p.add_argument("--id",required=True)
    p.add_argument("--key",type=Path,required=True,help="existing local device signing key")
    p.add_argument("--peer-public-key",required=True,help="already trusted target raw Ed25519 public key, 64 hex characters")
    p.add_argument("--confirm",required=True)
    p.add_argument("--max-wait",type=int,default=600)
    p.add_argument("--resume-on-abort",action="store_true",help="permit independent source simulation after irreversible pre-debit abort")
    args=p.parse_args()
    require_confirmation(args.confirm)
    if not wire.hex64(args.peer_public_key): p.error("target public key must be 64 lowercase hex characters")
    local=keys.public_key(args.key);peer=bytes.fromhex(args.peer_public_key)
    pins={wire.identity(local):local,wire.identity(peer):peer}
    if len(pins)!=2: p.error("distinct local and target keys required")
    print(json.dumps(watch_source(args.master,args.id,args.key,pins,confirm=args.confirm,max_wait=args.max_wait,resume_on_abort=args.resume_on_abort),sort_keys=True))

if __name__=="__main__": main()
