"""Opt-in V2 authoritative WorldStore integration.

Enrollment is deliberately limited to disposable worlds. Ordinary saves
continue with CAS and external latest-head evidence. Each debit/credit
is a short stopped-engine transaction; waiting for the network never
holds the world lock. V1 and older launchers fail closed on enrollment.
"""
import hashlib
import json
import math
import os
import stat
import time
from pathlib import Path
from copy import deepcopy
from . import shared_v2_capsule as cap, shared_transaction as tx, shared_contract as wire
from . import shared_identity as keys, shared_settlement as settlement, shared_world_fence as fence
from .shared_independent_release import atomic_private
from .world_store import validate, MAX_BYTES
from deployment.software_release import shared_external_fence

CONFIRM="DISPOSABLE_RESIDENT_ESCROW_V2_ONLY"
KEY="shared_resident_escrow_v2"
TABLE="shared_resident_escrow_v2"
MAX_EVENTS=128
# Separate resident ownership and resource history budgets. Preserve all
# signed rows and the existing checkpoint digest; no replay evidence deletion.
MAX_RESOURCE_EVENTS=8192
MAX_RESOURCE_PENDING=128
PENDING_LIMIT=MAX_BYTES+cap.LIMIT*2+16384

def confirm(value):
    if value!=CONFIRM: raise ValueError("v2 disposable owner confirmation")

def directory(root):
    return shared_external_fence(root).parent

def present(root):
    p=directory(root)/"v2.json"
    return p.exists() or p.is_symlink()

def sha(raw): return hashlib.sha256(raw).hexdigest()

def head(db):
    row=db.execute("SELECT id,payload,digest FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
    if not row or sha(row[1])!=row[2] or validate(json.loads(row[1]))!=row[1] or db.execute("SELECT value FROM metadata WHERE key='last_snapshot'").fetchone()!=(str(row[0]),):
        raise ValueError("v2 invalid current head")
    return row

def events(db,*,verify_resources=True):
    """Read the exact sorted digest projection of all retained journal rows.

    Fast callers must bind this projection to the external checkpoint (or
    already hold the verified writer transaction). Full audit rechecks all
    resource signatures. Never trust unanchored digest projections alone.
    """
    from . import shared_resource_archive as archive
    rows=archive.logical_rows(db,TABLE)
    resident_count=resource_count=contact_count=cooperative_count=0
    from . import shared_contact as contact
    from . import shared_resource_journal as resource, shared_group_decision as cooperative
    records={};summary=[];resources={};meal_groups={};resource_auth=None;cold_groups={};contacts={};cold_contacts={};previous=None
    for id,kind,uid,raw,digest,cold in rows:
        if previous==id: raise ValueError("v2 duplicate retained journal id")
        previous=id
        if (cold==1 and kind not in resource.KINDS) or (cold==2 and kind not in archive.RESIDENT_KINDS) or (cold==3 and kind not in contact.KINDS): raise ValueError("v2 archive kind")
        if kind not in ("export","import","refusal","refund",*resource.KINDS,*contact.KINDS,*cooperative.COOPERATIVE_KINDS) or not wire.hex64(id) or len(raw)>cap.LIMIT*2 or sha(raw)!=digest:
            raise ValueError("v2 journal integrity")
        if kind in cooperative.COOPERATIVE_KINDS:
            if kind in (cooperative.COOPERATIVE_KIND,cooperative.COOPERATIVE_ACTIONS_KIND): cooperative_count+=1
            value=json.loads(raw)
            if (cold or cooperative_count>cooperative.COOPERATIVE_LIMIT or uid!="cooperative:"+id
                    or tx.canonical(value)!=raw or (value["id"],value["kind"],value["subject"])!=(id,kind,uid)):
                raise ValueError("cooperative retained journal integrity")
            if kind==cooperative.COOPERATIVE_EXECUTION_KIND:
                from .shared_capture_receipt import verify_retained_terminal
                verify_retained_terminal(db,value,resource.enrollment(db) if verify_resources else None)
            elif kind==cooperative.COOPERATIVE_COUNTER_KIND:
                from .shared_capture_receipt import verify_counter_confirmation
                verify_counter_confirmation(db,value,resource.enrollment(db) if verify_resources else None)
            elif verify_resources: cooperative.verify_cooperative_event(value,resource.enrollment(db))
            summary.append([id,kind,uid,digest]);continue
        if kind in contact.KINDS:
            if not cold: contact_count+=1
            value=json.loads(raw)
            if cold not in (0,3) or contact_count>contact.MAX_EVENTS or tx.canonical(value)!=raw:
                raise ValueError("contact journal integrity")
            contact.project(contacts,value,id,kind,uid)
            if cold: contact.project(cold_contacts,value,id,kind,uid)
            if verify_resources: contact.verify(value,resource.enrollment(db))
            summary.append([id,kind,uid,digest]);continue
        if kind in resource.KINDS:
            if cold: archive.project(cold_groups,id,kind,uid,raw)
            else: resource_count+=1
            if resource_count>MAX_RESOURCE_EVENTS or uid!="resource:"+id:
                raise ValueError("v2 resource journal capacity or identity")
            if verify_resources:
                value=json.loads(raw)
                if tx.canonical(value)!=raw or (value["id"],value["kind"],value["subject"])!=(id,kind,uid):
                    raise ValueError("v2 resource journal record")
                if resource_auth is None: resource_auth=resource.enrollment(db)
                resource.add_history(resources,value,resource_auth,meal_groups)
            summary.append([id,kind,uid,digest])
            continue
        if not cold: resident_count+=1
        if resident_count>2*MAX_EVENTS: raise ValueError("v2 resident journal capacity")
        value=json.loads(raw)
        if tx.canonical(value)!=raw or set(value)!={"id","kind","subject","capsule","receipt"} or (value["id"],value["kind"],value["subject"])!=(id,kind,uid):
            raise ValueError("v2 journal record")
        records[id]=value
        generation=cap.generation(value["capsule"]["body"]["offer"]["body"])
        if kind in ("refusal","refund"):
            verify_terminal_event(value)
            if kind=="refund": generation+=1
        summary.append([id,kind,uid,digest,generation] if generation else [id,kind,uid,digest])
    subjects={}
    for row in summary:
        if row[1] not in (*resource.KINDS,*contact.KINDS,*cooperative.COOPERATIVE_KINDS):
            subjects.setdefault(row[2],[]).append(row)
    archive.verify_closed(cold_groups)
    contact.verify_groups(contacts)
    contact.verify_groups(cold_contacts,closed=True,allow_expired=True)
    if resources:
        resource.verify_groups(resources)
        from .shared_capture_meal import verify_history as verify_meal_history
        verify_meal_history(meal_groups)
    for group in subjects.values():
        chain=sorted(group,key=lambda row:row[4] if len(row)==5 else 0)
        first=records[chain[0][0]]
        first_offer=first["capsule"]["body"]["offer"]["body"]
        offset=cap.generation(first_offer) if first["kind"] in ("import","refusal") and "forwardOf" in first_offer else 0
        if (chain[0][4] if len(chain[0])==5 else 0)!=offset:
            raise ValueError("v2 journal generation integrity")
        for left,right in zip(chain,chain[1:]):
            first,second=records[left[0]],records[right[0]]
            body=second["capsule"]["body"];offer=body["offer"]["body"]
            delta=event_generation(second)-event_generation(first)
            retry="retryOf" in offer and second["kind"]!="refund"
            expected_delta=2 if retry and first["kind"]=="refusal" else 1
            from . import shared_ownership_trail as trail
            if trail.historical(offer) and not retry and second["kind"] in ("import","refusal") and first["kind"]=="export":
                verify_return_pair(first,"import",offer,offer["targetScope"],source_scope=body["sourceScope"])
                expected_delta=cap.generation(offer)-event_generation(first)
            if delta!=expected_delta or delta<=0: raise ValueError("v2 journal generation integrity")
            if second["kind"]=="refund":
                if first["kind"]!="export" or first["capsule"]!=second["capsule"]:
                    raise ValueError("v2 refund journal chain")
            elif retry:
                kind="import" if second["kind"]=="refusal" else second["kind"]
                verify_retry_pair(first,kind,offer,body["sourceScope"] if kind=="export" else offer["targetScope"],source_scope=body["sourceScope"])
            elif first["kind"] in ("refusal","refund") and not (first["kind"]=="refund" and second["kind"]=="export" and "forwardOf" in offer):
                raise ValueError("v2 terminal migration chain")
            else:
                kind="import" if second["kind"]=="refusal" else second["kind"]
                if "forwardOf" in offer:
                    if kind!="export": raise ValueError("v2 unexpected forward arrival history")
                    verify_forward_pair(first,offer,body["sourceScope"])
                else:
                    verify_return_pair(first,kind,offer,body["sourceScope"] if kind=="export" else offer["targetScope"],source_scope=body["sourceScope"])
    return summary

def checkpoint(envelope,sid,digest,log):
    return {"version":2,"enrollmentDigest":cap.hash_value(envelope),"head":sid,"digest":digest,"journalDigest":cap.hash_value(log)}

def matches(value,base):
    return value==base or (isinstance(value,dict) and set(value)==set(base)|{"pendingDigest"} and wire.hex64(value["pendingDigest"]) and all(value[k]==v for k,v in base.items()))

def read_pending(root,cp,base):
    fd=os.open(directory(root)/"v2-pending.json",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077 or s.st_nlink!=1 or s.st_size>PENDING_LIMIT:
            raise ValueError("v2 pending file")
        raw=f.read(PENDING_LIMIT+1)
    if len(raw)>PENDING_LIMIT or sha(raw)!=cp.get("pendingDigest"): raise ValueError("v2 pending digest")
    v=json.loads(raw)
    if tx.canonical(v)!=raw or set(v)!={"previous","next","data","event","now","deltaAudit"} or v["previous"]!=base or not matches(cp,v["next"]) or v["next"]["head"]<=base["head"] or sha(validate(v["data"]))!=v["next"]["digest"] or type(v["now"]) not in (int,float) or not math.isfinite(v["now"]) or type(v["deltaAudit"]) is not bool:
        raise ValueError("v2 pending transition")
    return v

def guard(root,db,*,replay=False):
    """Validate exact current world and journal, never read an older branch."""
    try:
        path=directory(root)
        keys.private_dir(path)
        envelope=settlement.private_read(path/"v2.json");body=envelope["body"]
        if set(body)!={"version","kind","owner","public","scope","worldId","pathDigest"} or type(body["version"]) is not int or body["version"]!=2 or body["kind"]!="resident_escrow_v2" or body["pathDigest"]!=path.name.removeprefix(".neonocean-shared-quarantine-") or body["scope"]!=cap.scope(body["owner"],body["worldId"],body["pathDigest"]):
            raise ValueError("v2 enrollment binding")
        pub=bytes.fromhex(body["public"])
        cap.verify("enroll",envelope,body["owner"],{body["owner"]:pub})
        if db.execute("SELECT value FROM metadata WHERE key=?",(KEY,)).fetchone()!=(tx.canonical(envelope).decode("ascii"),):
            raise ValueError("v2 enrollment database missing")
        fence.require_no_birth(db);fence.require_no_apply(db)
        if fence.read(db) is not None: raise ValueError("v2 legacy reservation conflict")
        sid,raw,digest=head(db);log=events(db,verify_resources=False)
        no_resurrection(json.loads(raw),log)
        base=checkpoint(envelope,sid,digest,log)
        cp=settlement.private_read(path/"v2-head.json")
        if matches(cp,base): return (body,None) if replay else body
        if replay: return body,read_pending(root,cp,base)
        raise ValueError("v2 latest external head mismatch")
    except (KeyError,TypeError,AttributeError,OSError) as exc:
        raise ValueError("v2 evidence missing or invalid") from exc

def ota_anchor(root,db):
    """Read-only exact ownership anchor for a frozen SQLite backup.

    The existing guard verifies enrollment signature, retained external head,
    current journal and anti-resurrection invariant. This does NOT grant OTA
    activation or allow a caller to rewind the authoritative checkpoint.
    Caller holds the stopped-world locks for any backup operation.
    """
    authority=guard(root,db)
    sid,raw,digest=head(db)
    journal=events(db)
    path=directory(root)
    enrollment=settlement.private_read(path/"v2.json")
    cp=settlement.private_read(path/"v2-head.json")
    expected=checkpoint(enrollment,sid,digest,journal)
    if not matches(cp,expected): raise ValueError("v2 OTA checkpoint mismatch")
    receipts={};cancellations={}
    for entry in path.iterdir():
        if entry.name in ("v2.json","v2-head.json","v2-pending.json"): continue
        if entry.name.startswith("v2-cancelled-offer-") and entry.name.endswith(".json"):
            id=entry.name.removeprefix("v2-cancelled-offer-").removesuffix(".json")
            if not wire.hex64(id) or retained_id(db,id):
                raise ValueError("v2 OTA cancellation identity")
            proof=settlement.private_read(entry)
            body=cap.verify("cancelled_before_debit",proof,authority["owner"],{authority["owner"]:bytes.fromhex(authority["public"])})
            if (not isinstance(body,dict) or set(body)!={"version","id","offerDigest","sourceScope"}
                    or type(body["version"]) is not int or body["version"]!=2 or body["id"]!=id
                    or body["sourceScope"]!=authority["scope"] or not wire.hex64(body["offerDigest"])):
                raise ValueError("v2 OTA cancellation binding")
            cancellations[id]=cap.hash_value(proof)
            continue
        if not entry.name.startswith("v2-delivery-") or not entry.name.endswith(".json"):
            raise ValueError("v2 OTA unknown external evidence")
        id=entry.name.removeprefix("v2-delivery-").removesuffix(".json")
        if not wire.hex64(id): raise ValueError("v2 OTA delivery identity")
        event=existing(db,id,"export")
        if event is None: raise ValueError("v2 OTA delivery without export")
        receipt=settlement.private_read(entry)
        body=receipt.get("body",{})
        offer=event["capsule"]["body"]["offer"]["body"]
        if body!={"version":2,"id":id,"capsuleDigest":cap.hash_value(event["capsule"]),"targetScope":offer["targetScope"]}:
            raise ValueError("v2 OTA delivery receipt binding")
        receipts[id]=cap.hash_value(receipt)
    return {"version":1,"scope":authority["scope"],"checkpoint":expected,"receipts":receipts,"cancellations":cancellations}

def require_ota_ownership_unchanged(before,after):
    """Ordinary trial saves may advance the head, never the ownership ledger."""
    if (before["version"]!=1 or after["version"]!=1 or before["scope"]!=after["scope"]
            or before["receipts"]!=after["receipts"]
            or before.get("cancellations",{})!=after.get("cancellations",{})
            or before["checkpoint"]["enrollmentDigest"]!=after["checkpoint"]["enrollmentDigest"]
            or before["checkpoint"]["journalDigest"]!=after["checkpoint"]["journalDigest"]
            or after["checkpoint"]["head"]<before["checkpoint"]["head"]):
        raise ValueError("v2 OTA ownership changed; rollback prohibited")
    return True

def backup_ota_candidate(master,backup,*,confirmation):
    """Prepare an exact, private SQLite backup and matching external anchor.

    No release pointer, external head or running-world state is changed.
    The returned anchor is a prerequisite, not authority to restore it.
    """
    confirm(confirmation)
    import sqlite3
    from contextlib import closing
    from deployment.software_release import file_digest
    backup=Path(backup)
    if backup.exists() or backup.is_symlink(): raise ValueError("v2 OTA backup already exists")
    keys.private_dir(backup.parent)
    def run(store,scope):
        before=ota_anchor(store.root,store.db)
        # Never stage a backup in the live world or retained evidence directory.
        resolved=backup.resolve()
        if resolved.is_relative_to(store.root.resolve()) or resolved.is_relative_to(directory(store.root).resolve()):
            raise ValueError("v2 OTA backup path overlaps authority")
        fd=os.open(backup,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600);os.close(fd)
        try:
            with closing(sqlite3.connect(backup)) as target:
                store.db.backup(target)
            with closing(sqlite3.connect(backup.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                if db.execute("PRAGMA quick_check").fetchone()!=("ok",): raise ValueError("v2 OTA backup integrity")
                if ota_anchor(store.root,db)!=before: raise ValueError("v2 OTA backup anchor mismatch")
            with backup.open("rb") as stream: os.fsync(stream.fileno())
            settlement.sync_dir(backup.parent)
            return {"anchor":before,"sha256":file_digest(backup)}
        except BaseException:
            backup.unlink(missing_ok=True)
            raise
    return fence.with_stopped_active(master,run)

def verify_ota_reader(master,backup,record,candidate_repo,*,confirmation):
    """Validate a previously signature-verified candidate reader on frozen DB.

    Caller supplies an extracted, already verified release directory.
    The stopped-world locks and external anchor must still match. This
    is a reader compatibility gate, not release activation or rollback.
    """
    confirm(confirmation)
    import subprocess
    import sys
    import sqlite3
    from contextlib import closing
    from deployment.software_release import file_digest
    backup=Path(backup).resolve(strict=True)
    candidate=Path(candidate_repo).resolve(strict=True)
    if not (candidate/"services/shared_v2_store.py").is_file():
        raise ValueError("v2 OTA candidate lacks ownership reader")
    if not isinstance(record,dict) or set(record)!={"anchor","sha256"} or file_digest(backup)!=record["sha256"]:
        raise ValueError("v2 OTA backup digest mismatch")
    def run(store,scope):
        before=ota_anchor(store.root,store.db)
        if before!=record["anchor"]: raise ValueError("v2 OTA frozen anchor changed")
        with closing(sqlite3.connect(backup.as_uri()+"?mode=ro",uri=True)) as db:
            if ota_anchor(store.root,db)!=before: raise ValueError("v2 OTA backup anchor mismatch")
        code=("import sys,sqlite3,json;from pathlib import Path;"
              "sys.path.insert(0,sys.argv[1]);"
              "from services.shared_v2_store import ota_anchor;"
              "db=sqlite3.connect(Path(sys.argv[3]).as_uri()+'?mode=ro',uri=True);"
              "print(json.dumps(ota_anchor(Path(sys.argv[2]),db),sort_keys=True,separators=(',',':')));db.close()")
        try:
            result=subprocess.run([sys.executable,"-I","-B","-c",code,str(candidate),str(store.root.resolve()),str(backup)],
                                  capture_output=True,text=True,check=True,timeout=30)
            observed=json.loads(result.stdout)
        except (OSError,subprocess.SubprocessError,ValueError) as exc:
            raise ValueError("v2 OTA candidate rejects ownership schema") from exc
        if observed!=before or ota_anchor(store.root,store.db)!=before or file_digest(backup)!=record["sha256"]:
            raise ValueError("v2 OTA candidate anchor mismatch")
        return True
    return fence.with_stopped_active(master,run)

def latest_roles(log):
    roles={}
    for row in log:
        if row[1] not in ("export","import","refusal","refund"): continue
        generation=row[4] if len(row)==5 else 0
        if row[2] not in roles or generation>roles[row[2]][0]:
            roles[row[2]]=(generation,row[1])
    return roles

def no_resurrection(data,log):
    live={c["uuid"] for c in data["world"]["creatures"]}
    if any(kind in ("export","refusal") and uid in live for uid,(_,kind) in latest_roles(log).items()):
        raise ValueError("v2 exported resident cannot return")

def verify_return_pair(previous,kind,offer,local_scope,*,source_scope=None):
    prior=previous["capsule"]["body"];old=prior["offer"]["body"]
    ref=offer.get("returnOf")
    from . import shared_ownership_trail as trail
    if trail.historical(offer):
        opening,latest,holder_scope=trail.verify(offer)
        if kind=="export":
            valid=(previous["kind"]=="import" and previous["capsule"]==latest["capsule"]
                   and previous["receipt"]==latest["receipt"] and local_scope==holder_scope)
        else:
            valid=(kind=="import" and previous["kind"]=="export" and previous["capsule"]==opening["capsule"]
                   and local_scope==offer["targetScope"] and (source_scope is None or source_scope==holder_scope))
        if not valid or previous["subject"]!=offer["subject"]:
            raise ValueError("v2 historical return local ownership binding")
        return True
    if (ref!=cap.next_reference(previous["capsule"])
            or previous["subject"]!=offer["subject"] or previous["kind"]==kind
            or (offer["source"],offer["target"])!=(old["target"],old["source"])
            or offer["targetScope"]!=prior["sourceScope"]
            or (source_scope is not None and source_scope!=old["targetScope"])
            or local_scope!=(old["targetScope"] if kind=="export" else prior["sourceScope"])):
        raise ValueError("v2 return ownership generation binding")
    return True

def forward_reference(previous):
    """Current holder's exact committed arrival or restored escrow."""
    if previous["kind"] not in ("import","refund"): raise ValueError("v2 forward requires committed ownership")
    body=previous["capsule"]["body"];old=body["offer"]["body"]
    n=event_generation(previous)+1
    if n>cap.MAX_GENERATION: raise ValueError("v2 forward generation capacity")
    refunded=previous["kind"]=="refund"
    receipt=verify_terminal_event(previous) if refunded else previous["receipt"]
    result={"id":old["id"],"capsuleDigest":cap.hash_value(previous["capsule"]),
            "generation":n,"previousSource":old["target"] if refunded else old["source"],
            "sourceScope":body["sourceScope"] if refunded else old["targetScope"],
            "receiptDigest":cap.hash_value(receipt)}
    if refunded: result["refunded"]=True
    return result


def require_forward_arrival_receipt(previous,auth):
    body=previous["capsule"]["body"];old=body["offer"]["body"]
    if previous["kind"]=="refund":
        if old["source"]!=auth["owner"] or body["sourceScope"]!=auth["scope"] or previous["receipt"]["sourcePublic"]!=auth["public"]:
            raise ValueError("v2 forward refund owner")
        verify_terminal_event(previous)
        return
    expected={"version":2,"id":old["id"],"capsuleDigest":cap.hash_value(previous["capsule"]),"targetScope":auth["scope"]}
    if (previous["kind"]!="import" or old["target"]!=auth["owner"] or old["targetScope"]!=auth["scope"]
            or cap.verify("imported",previous["receipt"],auth["owner"],{auth["owner"]:bytes.fromhex(auth["public"])})!=expected):
        raise ValueError("v2 forward arrival receipt")


def verify_forward_pair(previous,offer,local_scope):
    old=previous["capsule"]["body"]["offer"]["body"]
    ref=forward_reference(previous)
    owner=old["source"] if previous["kind"]=="refund" else old["target"]
    if (previous["subject"]!=offer["subject"] or offer["source"]!=owner
            or local_scope!=ref["sourceScope"] or offer["target"] in (old["source"],old["target"])
            or offer["forwardOf"]!=ref):
        raise ValueError("v2 forward ownership generation binding")


def event_generation(event):
    return cap.generation(event["capsule"]["body"]["offer"]["body"])+(event["kind"]=="refund")


def retry_reference(previous):
    if previous["kind"] not in ("refund","refusal"): raise ValueError("v2 retry terminal required")
    body=previous["capsule"]["body"];old=body["offer"]["body"]
    n=cap.generation(old)+2
    if n>cap.MAX_GENERATION: raise ValueError("v2 retry generation capacity")
    proof=verify_terminal_event(previous)
    ref={"id":old["id"],"capsuleDigest":cap.hash_value(previous["capsule"]),
            "generation":n,"sourceScope":body["sourceScope"],"targetScope":old["targetScope"],
            "refusalDigest":cap.hash_value(proof)}
    if cap.is_return(old):
        ref["returnOf"]=old["returnOf"] if "returnOf" in old else old["retryOf"]["returnOf"]
    return ref


def verify_retry_pair(previous,kind,offer,local_scope,*,source_scope=None):
    body=previous["capsule"]["body"];old=body["offer"]["body"]
    if (previous["kind"]!=("refund" if kind=="export" else "refusal")
            or previous["subject"]!=offer["subject"]
            or (offer["source"],offer["target"])!=(old["source"],old["target"])
            or offer["targetScope"]!=old["targetScope"]
            or local_scope!=(body["sourceScope"] if kind=="export" else old["targetScope"])
            or (source_scope is not None and source_scope!=body["sourceScope"])
            or offer["retryOf"]!=retry_reference(previous)):
        raise ValueError("v2 retry ownership generation binding")


def authorize_generation(db,kind,offer,local_scope,*,source_scope=None):
    rows=[json.loads(raw) for raw in resident_subject_payloads(db,offer["subject"])]
    if "retryOf" in offer:
        if not rows or kind not in ("export","import"): raise ValueError("v2 retry history unavailable")
        verify_retry_pair(max(rows,key=event_generation),kind,offer,local_scope,source_scope=source_scope)
        return cap.generation(offer)
    if "forwardOf" in offer:
        generation=cap.generation(offer);ref=offer["forwardOf"]
        if kind=="import":
            # A forward arrival may only enter a world that has never
            # owned/refused this UUID. No arbitrary revisit or history skip.
            if rows or local_scope!=offer["targetScope"] or (source_scope is not None and source_scope!=ref["sourceScope"]):
                raise ValueError("v2 forward destination ownership conflict")
            return generation
        if kind!="export" or not rows:
            raise ValueError("v2 forward source arrival unavailable")
        previous=max(rows,key=event_generation)
        verify_forward_pair(previous,offer,local_scope)
        from .shared_resource_journal import enrollment
        require_forward_arrival_receipt(previous,enrollment(db))
        return generation
    if "returnOf" not in offer:
        if rows: raise ValueError("v2 subject or transaction already used")
        return False
    if not rows: raise ValueError("v2 return ownership generation unavailable")
    previous=max(rows,key=event_generation)
    if previous["kind"] in ("refund","refusal"): raise ValueError("v2 terminal refund subject")
    verify_return_pair(previous,kind,offer,local_scope,source_scope=source_scope)
    return cap.generation(offer)


def forward_candidates(store,auth,remote,*,limit=32):
    """Return bounded signed-snapshot hints, only for present imported founders.

    The source writer rechecks the exact anchored arrival at debit. A hint
    is not a transferable receipt or an independent ownership permit.
    """
    current=store.load()
    result={}
    for c in sorted(current["data"]["world"]["creatures"],key=lambda row:row["uuid"]):
        uid=c["uuid"]
        lineage=current["data"]["life"]["lineage"].get(uid,{})
        from .world_migration import THERMAL
        if (c["spec"]["id"] not in THERMAL or c.get("stage")!="adult" or c.get("protected")
                or c.get("favorite") or c.get("companion_name") or c.get("brooding") or c.get("partner_uuid")
                or c.get("parents") or lineage.get("parents") or lineage.get("children")
                or c.get("health",0)<75 or c.get("energy",0)<50 or c.get("satiety",0)<60):
            continue
        rows=[json.loads(raw) for raw in resident_subject_payloads(store.db,uid)]
        if not rows: continue
        event=max(rows,key=event_generation)
        if event["kind"] not in ("import","refund"): continue
        old=event["capsule"]["body"]["offer"]["body"]
        if remote in (old["source"],old["target"]) or event_generation(event)>=cap.MAX_GENERATION: continue
        require_forward_arrival_receipt(event,auth)
        result[uid]=forward_reference(event)
        if len(result)>=limit: break
    return result


def return_candidates(store,auth,remote,*,limit=32):
    """Only the latest committed arrival can authorize a direct return.
    Never advertise a historical predecessor after a detour or a refund."""
    current=store.load();result={}
    for resident in sorted(current["data"]["world"]["creatures"],key=lambda row:row["uuid"]):
        uid=resident["uuid"]
        rows=[json.loads(raw) for raw in resident_subject_payloads(store.db,uid)]
        if not rows: continue
        event=max(rows,key=event_generation)
        if event["kind"]!="import" or event_generation(event)>=cap.MAX_GENERATION: continue
        body=event["capsule"]["body"];old=body["offer"]["body"]
        if old["source"]!=remote or old["target"]!=auth["owner"] or old["targetScope"]!=auth["scope"]: continue
        require_forward_arrival_receipt(event,auth)
        result[uid]=cap.next_reference(event["capsule"])
        if len(result)>=limit: break
    return result


def retry_candidates(store,auth,remote,*,limit=32):
    current=store.load();result={}
    for resident in sorted(current["data"]["world"]["creatures"],key=lambda row:row["uuid"]):
        uid=resident["uuid"]
        rows=[json.loads(raw) for raw in resident_subject_payloads(store.db,uid)]
        if not rows: continue
        event=max(rows,key=event_generation)
        if event["kind"]!="refund": continue
        body=event["capsule"]["body"];old=body["offer"]["body"]
        if old["source"]!=auth["owner"] or body["sourceScope"]!=auth["scope"] or old["target"]!=remote or cap.generation(old)+2>cap.MAX_GENERATION: continue
        try: result[uid]=retry_reference(event)
        except ValueError: continue
        if len(result)>=limit: break
    return result


def target_activation(master,scope=None):
    from .worlds import Worlds
    from . import shared_control
    worlds=Worlds(master)
    current=worlds.context()
    control=shared_control.read(master)
    if worlds.transitioning() or control["paused"] or (scope is not None and scope!=current):
        raise ValueError("v2 target activation unavailable")
    return cap.validate_activation({**current,"controlRevision":control["revision"]})

def receiver_admission(store,auth,offer,repo,now=None):
    """Recheck current receiver ownership, capacity and compatible habitat.

    This is a fresh read-only admission gate, not a credit reservation.
    The eventual frame import still independently validates its current head.
    """
    from . import shared_runtime as runtime, capacity_contract as capacity
    current=store.load()
    _,desc=runtime.project(current,repo,now)
    d=current["data"];life=d["life"];eco=d["ecology"]
    if auth["owner"]!=offer["target"] or auth["scope"]!=offer["targetScope"] or desc!=offer["descriptor"] or desc["mode"]!="natural":
        raise ValueError("v2 receiver admission owner or descriptor")
    if d["balance"]["boundaryMode"]!="open" or not eco.get("environment_enabled") or eco["quality"]<50 or eco["oxygen"]<45:
        raise ValueError("v2 receiver admission water or boundary")
    if resident_active_count(store.db)>=MAX_EVENTS:
        raise ValueError("v2 receiver admission history capacity")
    uid=offer["subject"]
    authorize_generation(store.db,"import",offer,auth["scope"])
    returning=cap.is_return(offer)
    if any(c["uuid"]==uid for c in d["world"]["creatures"]): raise ValueError("v2 receiver admission resident exists")
    tombstone=life["lineage"].get(uid)
    if returning:
        tombstone=tombstone or return_archive_tombstone(store,current,offer)
        from .shared_ownership_trail import original_destination
        if (not tombstone or tombstone.get("removed_at") is None or tombstone.get("death_at") is not None
                or tombstone.get("migration_to")!=original_destination(offer) or tombstone.get("children")):
            raise ValueError("v2 receiver admission return lineage")
    elif tombstone is not None or store.db.execute("SELECT 1 FROM lineage_archive WHERE uuid=? LIMIT 1",(uid,)).fetchone():
        raise ValueError("v2 receiver admission identity conflict")
    reserved=sum(runtime.whole(p["count"],1,capacity.RELEASE_RESIDENTS) for p in life["pairs"]+life["broods"])
    if not capacity.admits(len(d["world"]["creatures"]),reserved,len(life["lineage"])) or d["world"]["next_id"]>=2147483646 or d["world"].get("population_revision",0)>=2147483646:
        raise ValueError("v2 receiver admission population capacity")
    if "breedingTarget" in offer:
        from .shared_boundary_encounter import breeding_receiver_ready
        if not breeding_receiver_ready(current,offer,repo,now): raise ValueError("v2 maternal rendezvous unavailable")
    if "pursuitTarget" in offer:
        from .shared_boundary_encounter import pursuit_receiver_ready
        if not pursuit_receiver_ready(current,offer,repo,now): raise ValueError("v2 prey rendezvous unavailable")
    if "interaction" in offer:
        from .shared_boundary_encounter import interaction_receiver_ready
        if not interaction_receiver_ready(current,offer,repo,now): raise ValueError("v2 interaction unavailable")
    return True


def return_offer(master,key,source,subject,id,repo,*,confirmation,now=None,bind_activation=False):
    """Explicit original-owner return offer, never a unilateral resurrection."""
    confirm(confirmation)
    from .worlds import Worlds
    from .world_store import WorldStore
    worlds=Worlds(master);scope=worlds.context()
    if worlds.transitioning(): raise ValueError("v2 target transitioning")
    store=WorldStore(worlds.world_root(scope["worldId"]),readonly=True)
    try:
        store.db.execute("BEGIN")
        enrollment=owner_scope(store,scope,key)
        rows=[(raw,) for raw in resident_subject_payloads(store.db,subject)]
        if not rows or retained_id(store.db,id):
            raise ValueError("v2 return ownership generation unavailable")
        old=max((json.loads(row[0]) for row in rows),key=event_generation)
        if old["kind"] in ("refund","refusal"): raise ValueError("v2 terminal refund subject")
        prior=old["capsule"]["body"]["offer"]["body"]
        if old["kind"]!="export" or prior["target"]!=source:
            raise ValueError("v2 return original owner binding")
        current=store.load()
        archived=departure_archive_tombstone(store,current,old["capsule"],operation="return")
        result=cap.offer(current,repo,key,enrollment["scope"],source,subject,id,now,
            return_of=cap.next_reference(old["capsule"]),target_activation=target_activation(master,scope) if bind_activation else None,
            archived_tombstone=archived)
    finally: store.close()
    if worlds.context()!=scope or worlds.transitioning() or (bind_activation and result["body"]["targetActivation"]!=target_activation(master,scope)): raise ValueError("v2 target scope changed")
    return result

def enroll(master,key,*,confirmation):
    confirm(confirmation)
    def run(store,scope):
        if present(store.root):
            body=guard(store.root,store.db)
            if body["public"]!=keys.public_key(key).hex() or body["worldId"]!=scope["worldId"]:
                raise ValueError("v2 enrollment identity conflict")
            return body
        fence.require_unsealed(store.root);fence.require_unreserved(store.db)
        pub=keys.public_key(key);owner=wire.identity(pub)
        path=directory(store.root)
        body={"version":2,"kind":"resident_escrow_v2","owner":owner,"public":pub.hex(),
              "scope":cap.scope(owner,scope["worldId"],path.name.removeprefix(".neonocean-shared-quarantine-")),"worldId":scope["worldId"],
              "pathDigest":path.name.removeprefix(".neonocean-shared-quarantine-")}
        envelope=cap.signed("enroll",body,key)
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            sid,raw,digest=head(store.db)
            # Permanent path-derived barrier recognized by the existing
            # stable launcher before any new engine authority is published.
            path.mkdir(mode=0o700);settlement.sync_dir(path.parent)
            store.db.execute("CREATE TABLE "+TABLE+"(id TEXT PRIMARY KEY,kind TEXT NOT NULL,subject TEXT NOT NULL UNIQUE,payload BLOB NOT NULL,digest TEXT NOT NULL)")
            store.db.execute("INSERT INTO metadata VALUES(?,?)",(KEY,tx.canonical(envelope).decode("ascii")))
            settlement.put_once(path,"v2-head.json",checkpoint(envelope,sid,digest,[]))
            settlement.put_once(path,"v2.json",envelope)
        return guard(store.root,store.db)
    return fence.with_stopped_active(master,run)

def refund_id(capsule):
    return cap.hash_value({"kind":"refund","capsuleDigest":cap.hash_value(capsule)})

def verify_terminal_event(event):
    capsule=event["capsule"];offer=capsule["body"]["offer"]["body"]
    receipt=event["receipt"]
    if not isinstance(receipt,dict) or set(receipt)!={"proof","targetPublic","sourcePublic"}:
        raise ValueError("v2 terminal receipt shape")
    pins={offer["target"]:bytes.fromhex(receipt["targetPublic"]),offer["source"]:bytes.fromhex(receipt["sourcePublic"])}
    cap.verify_refusal(capsule,receipt["proof"],pins)
    expected=refund_id(capsule) if event["kind"]=="refund" else offer["id"]
    if event["id"]!=expected or event["subject"]!=offer["subject"]:
        raise ValueError("v2 terminal event binding")
    return receipt["proof"]

def terminal_event(kind,capsule,proof,pins):
    offer=capsule["body"]["offer"]["body"]
    event={"id":refund_id(capsule) if kind=="refund" else offer["id"],"kind":kind,
           "subject":offer["subject"],"capsule":capsule,
           "receipt":{"proof":proof,"targetPublic":pins[offer["target"]].hex(),"sourcePublic":pins[offer["source"]].hex()}}
    verify_terminal_event(event)
    return event

def require_life_continuity(db,current,data,log,event):
    """A migrated subject cannot be re-created by an ordinary engine save.

    Keep the authoritative death record through lineage pruning. A native
    death remains local to the current owner; this is not remote damage.
    """
    old_rows=current["life"]["lineage"];new_rows=data["life"]["lineage"]
    before={c["uuid"] for c in current["world"]["creatures"]}
    after={c["uuid"] for c in data["world"]["creatures"]}
    new_arrival=event["subject"] if event and event["kind"] in ("import","refund") else None
    epoch=current.get("archiveEpoch")
    for uid,(_,role) in latest_roles(log).items():
        old=old_rows.get(uid);new=new_rows.get(uid)
        if uid in after and uid not in before and uid!=new_arrival:
            raise ValueError("v2 migrated resident resurrection")
        if uid in after and new and new.get("death_at") is not None:
            raise ValueError("v2 dead resident cannot be live")
        if uid in before and uid not in after and (not new or (new.get("death_at") is None and new.get("removed_at") is None)):
            raise ValueError("v2 migrated resident disappearance without lineage")
        if role not in ("import","refund"): continue
        archived=None
        if isinstance(epoch,str):
            row=db.execute("SELECT payload,digest FROM lineage_archive WHERE epoch=? AND uuid=?",(epoch,uid)).fetchone()
            if row:
                if sha(row[0])!=row[1]: raise ValueError("v2 migrated lineage archive integrity")
                archived=json.loads(row[0])
                if not isinstance(archived,dict) or archived.get("uuid")!=uid:
                    raise ValueError("v2 migrated lineage archive identity")
        dead=old if old and old.get("death_at") is not None else archived if archived and archived.get("death_at") is not None else None
        if dead is None: continue
        fields=("death_at","death_cause","age_at_death","health_history")
        def same(row):
            return row is not None and all(row.get(k)==dead.get(k) for k in fields)
        if uid in after or (new is not None and not same(new)) or (new is None and not same(archived)):
            raise ValueError("v2 migrated death evidence changed")

def require_migration_isolation(current,data,event,*,repo=None):
    """A resident escrow is not a second ecology tick or stock transaction.

    Even an internally balanced candidate must not change unrelated residents,
    material stocks, or cumulative counters outside the exact signed debit/credit.
    """
    from .shared_transfer_plan import close
    uid=event["subject"]
    old,new=current["balance"],data["balance"]
    def others(snapshot):
        return {c["uuid"]:c for c in snapshot["world"]["creatures"] if c["uuid"]!=uid}
    if others(current)!=others(data):
        raise ValueError("v2 migration unrelated resident changed")
    # Migration must not advance any of the three simulation clocks or
    # rewrite unrelated persistent biological lineage.
    from .shared_resident_clock import snapshot_clocks
    if snapshot_clocks(current)!=snapshot_clocks(data):
        raise ValueError("v2 migration simulation clock changed")
    def other_lineage(snapshot):
        return {k:v for k,v in snapshot["life"]["lineage"].items() if k!=uid}
    if other_lineage(current)!=other_lineage(data):
        raise ValueError("v2 migration unrelated lineage changed")
    for domain,fields in (("life",("pairs","broods")),("territory",("sites",)),("world",("foods","installed_specs"))):
        if any(current[domain].get(k)!=data[domain].get(k) for k in fields):
            raise ValueError("v2 migration unrelated "+domain+" changed")
    if (old["stocks"]!=new["stocks"] or old["resourceLedger"]!=new["resourceLedger"]
            or current["ecology"]["detritus"]!=data["ecology"]["detritus"]
            or current["ecology"]["nutrients"]!=data["ecology"]["nutrients"]):
        raise ValueError("v2 migration unrelated resource changed")
    capsule=event["capsule"]["body"];offer=capsule["offer"]["body"]
    if event["kind"] in ("import","refund"):
        resident=next(c for c in data["world"]["creatures"] if c["uuid"]==uid)
        expected=None
        if event["kind"]=="import" and any(k in offer for k in ("pursuitTarget","breedingTarget","interaction")):
            from .shared_boundary_encounter import arrival_rendezvous
            from .shared_resident_clock import rebase,snapshot_clocks
            actor=deepcopy(capsule["creature"])
            rebase(actor,capsule["clocks"],snapshot_clocks(current))
            if "entrySide" in offer:
                actor["pos"]=cap.entry_position(actor,offer["entrySide"])
            actor["action"]="cruise"
            expected=arrival_rendezvous(current,offer,actor,repo or Path(__file__).resolve().parents[1])
        if resident.get("sharedRendezvous")!=expected:
            raise ValueError("v2 migration rendezvous binding")
        from .shared_territory_contact import arrival_claim
        claim=arrival_claim(current,offer,capsule["sourceScope"]) if event["kind"]=="import" else None
        if resident.get("sharedTerritoryClaim")!=claim:
            raise ValueError("v2 migration territory claim binding")
    moved=capsule["mass"]
    incoming=event["kind"] in ("import","refund")
    direction="In" if incoming else "Out"
    expected_material={k+direction:moved[k] for k in ("digest","gut")}
    expected_material["externalInput" if incoming else "externalOutput"]=moved["digest"]+moved["gut"]
    expected_body={"immigration" if incoming else "emigration":moved["body"]}
    for field,expected in (("materialLedger",expected_material),("bodyShadow",expected_body)):
        before,after=old[field],new[field]
        if set(before)!=set(after) or not set(expected)<=set(before):
            raise ValueError("v2 migration ledger fields changed")
        for key,value in before.items():
            if key in expected:
                if not close(after[key],value+expected[key]):
                    raise ValueError("v2 migration ledger delta "+key)
            elif after[key]!=value:
                raise ValueError("v2 migration unrelated ledger changed "+key)


def latest_resident_events(log):
    return [r for r in log if r[1] in ("export","import","refusal","refund")]


def resource_capacity(log,db=None):
    """Count exact anchored history and reserve terminal slots without
    re-verifying every historical signature during each engine save."""
    from . import shared_resource_journal as resource
    if db is not None:
        from . import shared_resource_archive as archive
        count,pending=archive.active_counts(db,TABLE)
        if not 0<=pending<=MAX_RESOURCE_PENDING: raise ValueError("v2 resource unresolved capacity")
        return count,pending
    counts={}
    for row in log:
        if row[1] in resource.KINDS: counts[row[1]]=counts.get(row[1],0)+1
    pending=counts.get("resource_debit",0)-counts.get("resource_settle",0)-counts.get("resource_refund",0)
    if not 0<=pending<=MAX_RESOURCE_PENDING: raise ValueError("v2 resource unresolved capacity")
    return sum(counts.values()),pending


def validate_save(db,data,event,*,now=None):
    log=events(db,verify_resources=False)
    current=json.loads(head(db)[1])
    if event is None:
        # Preserve the original exported/refused resident rejection contract.
        no_resurrection(data,log)
    require_life_continuity(db,current,data,log,event)
    from .shared_territory_contact import validate_change as validate_territory_lease
    validate_territory_lease(current,data,event)
    from .shared_territory_contact import validate_claims
    validate_claims(current,data,event)
    from .shared_capture_intent import validate_change as validate_capture_intent, validate_execution
    validate_capture_intent(current,data,event)
    validate_execution(current,data,event)
    from .shared_capture_meal import validate_change as validate_capture_meal, validate_retained_settlements
    validate_capture_meal(current,data,event,now=now)
    validate_retained_settlements(db,current,data)
    from .shared_group import validate_change as validate_shared_group
    validate_shared_group(current,data,event)
    if event is None: return
    if any(event["id"]==r[0] for r in log):
        raise ValueError("v2 subject or transaction already used")
    from . import shared_resource_journal as resource, shared_contact as contact, shared_group_decision as cooperative
    if event["kind"] in cooperative.COOPERATIVE_KINDS:
        if event["kind"]==cooperative.COOPERATIVE_COUNTER_KIND:
            from .shared_capture_receipt import verify_counter_confirmation
            verify_counter_confirmation(db,event,resource.enrollment(db))
            if current!=data: raise ValueError("counter confirmation must preserve ecology")
            return
        if event["kind"]==cooperative.COOPERATIVE_EXECUTION_KIND:
            raise ValueError("cooperative terminal must be derived from native save")
        if sum(r[1] in (cooperative.COOPERATIVE_KIND,cooperative.COOPERATIVE_ACTIONS_KIND) for r in log)>=cooperative.COOPERATIVE_LIMIT:
            raise ValueError("cooperative retained certificate capacity")
        no_resurrection(data,log)
        if event["kind"]==cooperative.COOPERATIVE_ACTIONS_KIND:
            cooperative.validate_actions_commit(db,current,data,event,now)
        else: cooperative.validate_plan_commit(db,current,data,event,now)
        return
    if event["kind"] in contact.KINDS:
        no_resurrection(data,log)
        request_id=event["attempt"]["body"]["offer"]["body"]["id"]
        contact.capacity(db,event["kind"],request_id)
        contact.validate_event(db,current,data,event,Path(__file__).resolve().parents[1])
        return
    if event["kind"] in resource.KINDS:
        count,pending=resource_capacity(log,db)
        delta=1 if event["kind"]=="resource_debit" else -1 if event["kind"] in ("resource_settle","resource_refund") else 0
        if count+1+pending+delta>MAX_RESOURCE_EVENTS or pending+delta>MAX_RESOURCE_PENDING or pending+delta<0:
            raise ValueError("v2 resource journal capacity reserved for committed resource settlements")
    elif event["kind"] not in ("refund","refusal") and resident_active_count(db)>=MAX_EVENTS:
        raise ValueError("v2 resident journal capacity")
    elif event["kind"] in ("refund","refusal") and resident_active_count(db)>=2*MAX_EVENTS:
        raise ValueError("v2 resident emergency terminal capacity")
    if event["kind"] in resource.KINDS:
        no_resurrection(data,log)
        resource.validate_event(db,current,data,event)
        return
    body=event["capsule"]["body"];offer=body["offer"]["body"]
    if event["kind"] in ("refund","refusal"):
        verify_terminal_event(event)
        if event["kind"]=="refund":
            previous=existing(db,offer["id"],"export")
            generation=cap.generation(offer)
            if previous is None or previous["capsule"]!=event["capsule"] or latest_roles(log).get(event["subject"])!=(generation,"export"):
                raise ValueError("v2 refund source ownership")
            returning=generation+1
        else:
            returning=authorize_generation(db,"import",offer,offer["targetScope"],source_scope=body["sourceScope"])
    else:
        if event["id"]!=offer["id"] or event["subject"]!=offer["subject"]:
            raise ValueError("v2 event identity binding")
        returning=authorize_generation(db,event["kind"],offer,body["sourceScope"] if event["kind"]=="export" else offer["targetScope"],source_scope=body["sourceScope"])
    prospective=[event["id"],event["kind"],event["subject"],""]+([returning] if returning else [])
    no_resurrection(data,log+[prospective])
    before={c["uuid"] for c in current["world"]["creatures"]}
    after={c["uuid"] for c in data["world"]["creatures"]};uid=event["subject"]
    if event["kind"]=="export":
        if uid not in before or after!=before-{uid}: raise ValueError("v2 export population")
    elif event["kind"] in ("import","refund"):
        if uid in before or after!=before|{uid}: raise ValueError("v2 import population")
    elif event["kind"]=="refusal":
        if uid in before or data!=current: raise ValueError("v2 refusal must preserve ecology")
    else: raise ValueError("v2 event kind")
    from .shared_ledger_gate import require_inventory
    from .shared_transfer_plan import totals,close,POOLS
    require_inventory(current);require_inventory(data)
    a,b=totals(current),totals(data);m=event["capsule"]["body"]["mass"]
    sign=0 if event["kind"]=="refusal" else (1 if event["kind"] in ("import","refund") else -1)
    if any(not close(b[k]-a[k],sign*m[k]) for k in POOLS): raise ValueError("v2 event conservation")
    if event["kind"]!="refusal": require_migration_isolation(current,data,event)

def append(db,event,sid,data,stamp):
    if event is None: return
    raw=tx.canonical(event)
    if len(raw)>cap.LIMIT*2: raise ValueError("v2 journal event size")
    from . import shared_resource_journal as resource, shared_contact as contact, shared_group_decision as cooperative
    if event["kind"] in (*resource.KINDS,*contact.KINDS,*cooperative.COOPERATIVE_KINDS):
        db.execute("INSERT INTO "+TABLE+" VALUES(?,?,?,?,?)",(event["id"],event["kind"],event["subject"],raw,sha(raw)))
        db.execute("INSERT OR REPLACE INTO metadata VALUES(\'migration_floor\',?)",(str(sid),))
        return
    if event["kind"]=="refund" or any(k in event["capsule"]["body"]["offer"]["body"] for k in ("returnOf","forwardOf","retryOf")):
        # Migrate the legacy UNIQUE(subject) table inside the same SQLite
        # transaction as the first return and retained checkpoint publication.
        # Old readers reject the second subject record rather than resurrect it.
        schema=db.execute("SELECT sql FROM sqlite_master WHERE name=?",(TABLE,)).fetchone()[0]
        if "subject TEXT NOT NULL UNIQUE" in schema:
            db.execute("ALTER TABLE "+TABLE+" RENAME TO "+TABLE+"_legacy")
            db.execute("CREATE TABLE "+TABLE+"(id TEXT PRIMARY KEY,kind TEXT NOT NULL,subject TEXT NOT NULL,payload BLOB NOT NULL,digest TEXT NOT NULL)")
            db.execute("INSERT INTO "+TABLE+" SELECT * FROM "+TABLE+"_legacy")
            db.execute("DROP TABLE "+TABLE+"_legacy")
    db.execute("CREATE INDEX IF NOT EXISTS shared_v2_resident_subject ON "+TABLE+"(subject)")
    db.execute("INSERT INTO "+TABLE+" VALUES(?,?,?,?,?)",(event["id"],event["kind"],event["subject"],raw,sha(raw)))
    if event["kind"]=="refusal": return
    db.execute("CREATE TABLE IF NOT EXISTS observe_migration_history(snapshot_id INTEGER NOT NULL,uid TEXT NOT NULL,direction TEXT NOT NULL,recorded_at REAL NOT NULL,life_clock REAL,reason TEXT NOT NULL,PRIMARY KEY(snapshot_id,uid))")
    db.execute("INSERT INTO observe_migration_history VALUES(?,?,?,?,?,?)",(sid,event["subject"],"departure" if event["kind"]=="export" else "arrival",stamp,data["life"].get("clock"),"shared_v2"))
    # Bind the derived movement row to the exact committed journal entry,
    # not merely the resident UUID. This is a local projection index;
    # the existing signed capsule and external journal remain authoritative.
    db.execute("CREATE TABLE IF NOT EXISTS shared_v2_movement_binding(request TEXT PRIMARY KEY,snapshot_id INTEGER NOT NULL,subject TEXT NOT NULL,kind TEXT NOT NULL,event_digest TEXT NOT NULL,UNIQUE(snapshot_id,subject))")
    db.execute("INSERT INTO shared_v2_movement_binding VALUES(?,?,?,?,?)",(event["id"],sid,event["subject"],event["kind"],sha(raw)))
    db.execute("INSERT OR REPLACE INTO metadata VALUES('migration_floor',?)",(str(sid),))

def advance(root,db,previous,sid,digest,raw,now,delta_audit,event,candidate):
    path=directory(root);envelope=settlement.private_read(path/"v2.json")
    old=settlement.private_read(path/"v2-head.json")
    new=checkpoint(envelope,sid,digest,events(db,verify_resources=False))
    if candidate is not None:
        if new!=candidate["next"] or not matches(old,new): raise ValueError("v2 replay result mismatch")
        guard(root,db);return
    base={k:v for k,v in old.items() if k!="pendingDigest"}
    if base["head"]!=previous or base["enrollmentDigest"]!=new["enrollmentDigest"] or sid<=previous:
        raise ValueError("v2 checkpoint transition")
    pending={"previous":base,"next":new,"data":json.loads(raw),"event":event,"now":now,"deltaAudit":delta_audit}
    encoded=tx.canonical(pending)
    if len(encoded)>PENDING_LIMIT: raise ValueError("v2 pending budget")
    atomic_private(path/"v2-pending.json",encoded)
    atomic_private(path/"v2-head.json",tx.canonical({**new,"pendingDigest":sha(encoded)}))

def recover_pending(root):
    """Caller owns engine lock; exact replay uses common atomic writer."""
    from .world_store import WorldStore
    if not present(root): return None
    store=WorldStore(root)
    try:
        body,candidate=guard(root,store.db,replay=True)
        if candidate is None: return None
        return store.save(candidate["data"],now=candidate["now"],expected_head=candidate["previous"]["head"],_v2_event=candidate["event"],_v2_replay=True)
    finally: store.close()

def owner_scope(store,scope,key):
    body=guard(store.root,store.db)
    if body["public"]!=keys.public_key(key).hex() or body["worldId"]!=scope["worldId"]:
        raise ValueError("v2 local owner scope")
    return body

def offer(master,key,source,subject,id,repo,*,confirmation,now=None,bind_activation=False):
    """Read-only target offer: no target reservation or snapshot lock persists."""
    confirm(confirmation)
    from .worlds import Worlds
    from .world_store import WorldStore
    worlds=Worlds(master);scope=worlds.context()
    if worlds.transitioning(): raise ValueError("v2 target transitioning")
    store=WorldStore(worlds.world_root(scope["worldId"]),readonly=True)
    try:
        store.db.execute("BEGIN")
        enrollment=owner_scope(store,scope,key)
        if (retained_id(store.db,id) or next(resident_subject_payloads(store.db,subject),None) is not None) or store.db.execute("SELECT 1 FROM lineage_archive WHERE uuid=? LIMIT 1",(subject,)).fetchone():
            raise ValueError("v2 target subject already used")
        result=cap.offer(store.load(),repo,key,enrollment["scope"],source,subject,id,now,target_activation=target_activation(master,scope) if bind_activation else None)
    finally: store.close()
    if worlds.context()!=scope or worlds.transitioning() or (bind_activation and result["body"]["targetActivation"]!=target_activation(master,scope)): raise ValueError("v2 target scope changed")
    return result

def resident_purpose_counts(db,source,target):
    """Per-peer incoming purpose history, including cold rows; call under an anchored read."""
    from . import shared_resource_archive as archive
    counts={"pursuit":0,"defense":0,"school":0,"territory":0,"breeding":0,"migration":0}
    for table,cold in ((TABLE,False),(archive.RESIDENT_TABLE,True)):
        if cold and not archive.present(db,table): continue
        for payload,digest in db.execute("SELECT payload,digest FROM "+table+" WHERE kind IN ('import','refusal')"):
            raw=archive.unpack(payload) if cold else payload
            if sha(raw)!=digest: raise ValueError("v2 purpose history digest")
            body=json.loads(raw)["capsule"]["body"]["offer"]["body"]
            if (body["source"],body["target"])!=(source,target): continue
            purpose=body["interaction"]["kind"] if "interaction" in body else "pursuit" if "pursuitTarget" in body else "breeding" if "breedingTarget" in body else "migration"
            counts[purpose]+=1
    return counts


def select_offer(master,key,source,source_snapshot,id,repo,*,confirmation,now=None,allow_returns=False,entry_side=None,pursuit_only=False,breeding_only=False,allow_forwards=False,ecology_cycle=False,historical_pins=None):
    """Owner-local automatic selection against an exact private source snapshot.

    Selects unused eligible founders, or explicitly enabled prior-owner returns. Returns a signed
    activation-bound offer and the exact target snapshot in one consistent
    read transaction. No remote snapshot retrieval, export or enrollment.
    """
    confirm(confirmation)
    from .worlds import Worlds
    from .world_store import WorldStore
    from .shared_eligibility import preview
    worlds=Worlds(master);scope=worlds.context()
    activation=target_activation(master,scope)
    if entry_side is not None and entry_side not in ("left","right"): raise ValueError("v2 entry side")
    if type(pursuit_only) is not bool or (pursuit_only and (entry_side is None or allow_returns)):
        raise ValueError("v2 pursuit selection requires a facing seam and first transfer")
    if type(breeding_only) is not bool or (breeding_only and (entry_side is None or allow_returns or pursuit_only)):
        raise ValueError("v2 breeding selection requires first-transfer facing seam")
    if type(allow_forwards) is not bool or (allow_forwards and entry_side is None): raise ValueError("v2 forward selection requires facing seam")
    if type(ecology_cycle) is not bool or (ecology_cycle and (entry_side is None or pursuit_only or breeding_only)):
        raise ValueError("v2 ecology cycle requires a facing seam and no exclusive purpose")
    store=WorldStore(worlds.world_root(scope["worldId"]),readonly=True)
    try:
        store.db.execute("BEGIN")
        enrollment=owner_scope(store,scope,key)
        if retained_id(store.db,id):
            raise ValueError("v2 transaction already used")
        if resident_active_count(store.db)>=MAX_EVENTS: raise ValueError("v2 resident journal capacity")
        target=store.load()
        validate(source_snapshot["data"])
        choices={}
        counts=resident_purpose_counts(store.db,source,enrollment["owner"]) if ecology_cycle else None
        # Bound work to the validated population. Deterministic selection
        # prevents competing workers from choosing different subjects.
        reserved_subjects={lease["subject"] for site in target["data"]["territory"]["sites"]
                           if isinstance((lease:=site.get("remoteLease")),dict) and lease.get("version")==2
                           and lease.get("device")==source and lease.get("targetScope")==enrollment["scope"]
                           and isinstance(lease.get("subject"),str)} if ecology_cycle else set()
        for resident in sorted(source_snapshot["data"]["world"]["creatures"],key=lambda row:(row["uuid"] not in reserved_subjects,row["uuid"])):
            uid=resident["uuid"]
            previous=[json.loads(raw) for raw in resident_subject_payloads(store.db,uid)]
            reference=None
            onward=None
            retry=None
            archived=None
            if previous:
                old=max(previous,key=event_generation)
                if allow_forwards and old["kind"]=="refusal":
                    hint=source_snapshot.get("retryCandidates",{}).get(uid)
                    if hint is None: continue
                    try:
                        verify_retry_pair(old,"import",{"id":id,"subject":uid,"source":source,"target":enrollment["owner"],"targetScope":enrollment["scope"],"retryOf":hint},enrollment["scope"])
                    except ValueError: continue
                    retry=hint
                elif not allow_returns or old["kind"] in ("refusal","refund"): continue
                prior=old["capsule"]["body"]["offer"]["body"]
                if retry is None:
                    if old["kind"]!="export" or cap.generation(prior)>=cap.MAX_GENERATION:
                        continue
                    reference=cap.next_reference(old["capsule"])
                    hint=source_snapshot.get("returnCandidates",{}).get(uid)
                    if isinstance(hint,dict) and "trail" in hint:
                        proposed={"id":id,"subject":uid,"source":source,"target":enrollment["owner"],
                                  "targetScope":enrollment["scope"],"returnOf":hint}
                        try:
                            cap.generation(proposed)
                            from .shared_ownership_trail import require_current_trust
                            require_current_trust(proposed,historical_pins)
                            verify_return_pair(old,"import",proposed,enrollment["scope"])
                        except (ValueError,TypeError,KeyError): continue
                        reference=hint
                    elif prior["target"]!=source or ("returnCandidates" in source_snapshot and hint!=reference):
                        continue
                    try:
                        archived=departure_archive_tombstone(store,target,old["capsule"],operation="return")
                    except ValueError:
                        continue
                    row=target["data"]["life"]["lineage"].get(uid) or archived
                    if not row or row.get("migration_to")!=prior["target"] or row.get("death_at") is not None or row.get("removed_at") is None or row.get("children") or row.get("parents"):
                        continue
                elif "returnOf" in retry:
                    retry_offer={"id":id,"subject":uid,"source":source,"target":enrollment["owner"],
                                 "targetScope":enrollment["scope"],"retryOf":retry}
                    try: archived=return_archive_tombstone(store,target,retry_offer)
                    except ValueError: continue
                    row=target["data"]["life"]["lineage"].get(uid) or archived
                    from .shared_ownership_trail import original_destination
                    if not row or row.get("migration_to")!=original_destination(retry_offer) or row.get("death_at") is not None or row.get("removed_at") is None or row.get("children") or row.get("parents"):
                        continue
                elif store.db.execute("SELECT 1 FROM lineage_archive WHERE uuid=? LIMIT 1",(uid,)).fetchone():
                    continue
            elif store.db.execute("SELECT 1 FROM lineage_archive WHERE uuid=? LIMIT 1",(uid,)).fetchone():
                continue
            if not previous:
                onward=source_snapshot.get("forwardCandidates",{}).get(uid) if allow_forwards else None
                # An imported founder requires an exact current-holder hint.
                source_row=source_snapshot["data"]["life"]["lineage"].get(uid,{})
                if wire.hex64(source_row.get("migration_from")) and onward is None: continue
                if onward is not None:
                    try: cap.generation({"id":id,"source":source,"target":enrollment["owner"],"forwardOf":onward})
                    except ValueError: continue
            # Cheap position check before projecting either committed head.
            if entry_side is not None:
                try: cap.entry_position(resident,entry_side)
                except ValueError: continue
            fresh=reference is None and retry is None
            interactions={}
            if ecology_cycle and fresh and any(k not in choices for k in ("pursuit","defense","school","territory")):
                from .shared_boundary_encounter import interaction_candidates
                try: interactions=interaction_candidates(source_snapshot,target,uid,repo,side=entry_side,now=now)
                except (ValueError,KeyError,TypeError,OverflowError): pass
            historical=reference is not None or onward is not None or retry is not None
            ordinary=preview(source_snapshot,target,uid,repo,now,returning=reference is not None or (retry is not None and "returnOf" in retry),extended=historical)["candidate"]
            if not ordinary and not interactions: continue
            prey=mate=None
            if ordinary and (pursuit_only or (ecology_cycle and fresh and "pursuit" not in choices)):
                from .shared_boundary_encounter import pursuit_target
                try: prey=pursuit_target(source_snapshot,target,uid,repo,side=entry_side,now=now)
                except ValueError:
                    if pursuit_only: continue
                if pursuit_only and prey is None: continue
            if ordinary and (breeding_only or (ecology_cycle and fresh and "breeding" not in choices)):
                from .shared_boundary_encounter import breeding_target
                try: mate=breeding_target(source_snapshot,target,uid,repo,side=entry_side,now=now)
                except ValueError:
                    if breeding_only: continue
                if breeding_only and mate is None: continue
            common=dict(return_of=reference,target_activation=activation,entry_side=entry_side,
                        archived_tombstone=archived,forward_of=onward,retry_of=retry)
            if ecology_cycle:
                if prey is not None:
                    choices.setdefault("pursuit",(uid,{**common,"pursuit_target":prey}))
                if mate is not None:
                    choices.setdefault("breeding",(uid,{**common,"breeding_target":mate,
                        "breeding_species":resident["spec"]["id"] if resident["spec"]["id"]!="humpback_whale" else None}))
                for purpose,value in interactions.items():
                    if "claimRequest" in value:
                        from .shared_territory_contact import offer_binding
                        if not offer_binding(target["data"],{"interaction":value,"source":source,"subject":uid,"targetScope":enrollment["scope"]}): continue
                        choices[purpose]=(uid,{**common,"interaction":value})
                    else: choices.setdefault(purpose,(uid,{**common,"interaction":value}))
                if ordinary: choices.setdefault("migration",(uid,common))
                if len(choices)==6: break
                continue
            offered=cap.offer(target,repo,key,enrollment["scope"],source,uid,id,now,**common,pursuit_target=prey,breeding_target=mate,
                breeding_species=resident["spec"]["id"] if mate is not None and resident["spec"]["id"]!="humpback_whale" else None)
            result={"offer":offered,"targetSnapshot":target}
            break
        else: result=None
        if ecology_cycle:
            result=None
            if choices:
                order=("pursuit","defense","school","territory","breeding","migration")
                purpose=min(choices,key=lambda p:(counts[p],order.index(p)))
                if "territory" in choices and "claimRequest" in choices["territory"][1].get("interaction",{}):
                    purpose="territory"
                uid,options=choices[purpose]
                offered=cap.offer(target,repo,key,enrollment["scope"],source,uid,id,now,**options)
                result={"offer":offered,"targetSnapshot":target}
    finally: store.close()
    if target_activation(master,scope)!=activation: raise ValueError("v2 target scope changed")
    return result

def resident_subject_payloads(db,subject):
    from . import shared_resource_archive as archive
    return archive.subject_payloads(db,TABLE,subject)


def resident_active_count(db):
    return db.execute("SELECT COUNT(*) FROM "+TABLE+" WHERE kind IN ('export','import','refusal','refund')").fetchone()[0]


def retained_kind(db,id):
    from . import shared_resource_archive as archive
    row=archive.lookup(db,TABLE,id)
    if row is None: return None
    if sha(row[0])!=row[1]: raise ValueError("v2 retained journal payload digest")
    return json.loads(row[0])["kind"]


def retained_id(db,id):
    from . import shared_resource_archive as archive
    return archive.lookup(db,TABLE,id) is not None


def existing(db,id,kind):
    from . import shared_resource_archive as archive
    row=archive.lookup(db,TABLE,id)
    if row is None: return None
    if sha(row[0])!=row[1]: raise ValueError("v2 retained journal payload digest")
    event=json.loads(row[0])
    if event["kind"]!=kind: raise ValueError("v2 transaction role conflict")
    return event

def cancelled_offer(root,enrollment,offered,pins):
    """An immutable local refusal of a not-yet-debited source offer."""
    o=cap.read_offer(offered,pins)
    if o["source"]!=enrollment["owner"]: raise ValueError("v2 cancellation source binding")
    path=directory(root)/("v2-cancelled-offer-"+o["id"]+".json")
    try: proof=settlement.private_read(path)
    except FileNotFoundError: return None
    expected={"version":2,"id":o["id"],"offerDigest":cap.hash_value(offered),
              "sourceScope":enrollment["scope"]}
    if cap.verify("cancelled_before_debit",proof,o["source"],pins)!=expected:
        raise ValueError("v2 cancellation evidence binding")
    return proof

def prepare_cancel(store,enrollment,key,pins,offered):
    """Caller owns the engine boundary; validate the exact no-debit state."""
    o=cap.read_offer(offered,pins)
    if o["source"]!=enrollment["owner"]: raise ValueError("v2 cancellation source binding")
    if existing(store.db,o["id"],"export") is not None:
        raise ValueError("v2 committed export requires bilateral settlement")
    old=cancelled_offer(store.root,enrollment,offered,pins)
    if old is not None: return old
    path=directory(store.root)
    # Keep cancellation evidence indefinitely; the active resident budget
    # must not count historical no-debit cancellations.
    return cap.signed("cancelled_before_debit",{"version":2,"id":o["id"],"offerDigest":cap.hash_value(offered),
                     "sourceScope":enrollment["scope"]},key)

def persist_cancel(store,enrollment,key,pins,offered,proof):
    expected=prepare_cancel(store,enrollment,key,pins,offered)
    if expected!=proof: raise ValueError("v2 cancellation candidate changed")
    return settlement.put_once(directory(store.root),"v2-cancelled-offer-"+offered["body"]["id"]+".json",proof)

def cancel_uncommitted_offer(master,key,pins,offered,*,confirmation):
    """Cancel an exact offer under the same stopped-world locks as debit.

    Committed exports cannot be cancelled here. Pending external checkpoint
    recovery must finish first; never replace a committed capsule with a
    cancellation or restore a resident based on a network timeout.
    """
    confirm(confirmation)
    o=cap.read_offer(offered,pins)
    def run(store,scope):
        enrollment=owner_scope(store,scope,key)
        proof=prepare_cancel(store,enrollment,key,pins,offered)
        return persist_cancel(store,enrollment,key,pins,offered,proof)
    return fence.with_stopped_active(master,run)

def export(master,key,pins,offered,target_snapshot,repo,*,confirmation,now=None):
    """Debit only the current source. No export proof is returned before COMMIT."""
    confirm(confirmation);o=cap.read_offer(offered,pins)
    def run(store,scope):
        enrollment=owner_scope(store,scope,key)
        old=existing(store.db,o["id"],"export")
        if old is not None:
            if old["capsule"]["body"]["offer"]!=offered: raise ValueError("v2 export replay conflict")
            return old["capsule"]
        if cancelled_offer(store.root,enrollment,offered,pins) is not None:
            raise ValueError("v2 offer cancelled before debit")
        from .shared_ownership_trail import require_current_trust
        require_current_trust(o,pins)
        current=store.load()
        returning=authorize_generation(store.db,"export",o,enrollment["scope"])
        after,capsule=cap.debit(current,target_snapshot,offered,key,pins,enrollment["scope"],repo,now,returning=cap.is_return(o))
        event={"id":o["id"],"kind":"export","subject":o["subject"],"capsule":capsule,"receipt":None}
        store.save(after,now=now,expected_head=current["snapshotId"],_v2_event=event)
        return capsule
    return fence.with_stopped_active(master,run)

def import_resident(master,key,pins,capsule,repo,*,confirmation,now=None):
    """Credit to the latest target head, or leave the capsule in transit."""
    confirm(confirmation);body,o=cap.read_capsule(capsule,pins)
    def run(store,scope):
        enrollment=owner_scope(store,scope,key)
        old=existing(store.db,o["id"],"import")
        if old is not None:
            if old["capsule"]!=capsule: raise ValueError("v2 import replay conflict")
            return old["receipt"]
        returning=authorize_generation(store.db,"import",o,enrollment["scope"],source_scope=body["sourceScope"])
        if not cap.is_return(o) and store.db.execute("SELECT 1 FROM lineage_archive WHERE uuid=? LIMIT 1",(o["subject"],)).fetchone():
            raise ValueError("v2 archived subject conflict")
        current=store.load()
        after=cap.credit(current,capsule,key,pins,enrollment["scope"],repo,now,returning=cap.is_return(o),
                         return_tombstone=return_archive_tombstone(store,current,o) if cap.is_return(o) else None)
        receipt=cap.signed("imported",{"version":2,"id":o["id"],"capsuleDigest":cap.hash_value(capsule),"targetScope":o["targetScope"]},key)
        event={"id":o["id"],"kind":"import","subject":o["subject"],"capsule":capsule,"receipt":receipt}
        store.save(after,now=now,expected_head=current["snapshotId"],_v2_event=event)
        return receipt
    return fence.with_stopped_active(master,run)


def refuse_resident(master,key,pins,capsule,*,confirmation,now=None):
    """Explicit target refusal of escrow at its current generation, durably committed.
    The same journal transaction prevents all later imports of this capsule.
    """
    confirm(confirmation);body,o=cap.read_capsule(capsule,pins)
    def run(store,scope):
        enrollment=owner_scope(store,scope,key)
        if enrollment["owner"]!=o["target"] or enrollment["scope"]!=o["targetScope"]:
            raise ValueError("v2 refusal target scope")
        old=existing(store.db,o["id"],"refusal")
        if old is not None:
            if old["capsule"]!=capsule: raise ValueError("v2 refusal replay conflict")
            return verify_terminal_event(old)
        proof=cap.signed("refused",cap.refusal_body(capsule),key)
        event=terminal_event("refusal",capsule,proof,pins)
        current=store.load()
        store.save(current["data"],now=now,expected_head=current["snapshotId"],_v2_event=event)
        return proof
    return fence.with_stopped_active(master,run)

def departure_archive_tombstone(store,current,capsule,*,operation,expected_role=None):
    """Resolve a pruned departure from the owner archive, not remote input.

    The caller binds the exact committed export and normal signed return or
    refusal. The archive cannot independently authorize a new resident.
    """
    o=capsule["body"]["offer"]["body"]
    uid=o["subject"]
    if uid in current["data"]["life"]["lineage"]:
        return None
    if latest_roles(events(store.db)).get(uid)!=(expected_role if expected_role is not None else (cap.generation(o),"export")):
        raise ValueError("v2 "+operation+" source ownership")
    row=store.archived_lineage(uid,current["data"],current["snapshotId"])
    if (not isinstance(row,dict) or row.get("uuid")!=uid
            or row.get("species_id")!=capsule["body"]["lineage"]["species_id"]
            or row.get("removed_at") is None or row.get("death_at") is not None
            or row.get("migration_to")!=o["target"] or row.get("children") or row.get("parents")):
        raise ValueError("v2 "+operation+" archived departure unavailable")
    return row


def refund_archive_tombstone(store,current,capsule):
    return departure_archive_tombstone(store,current,capsule,operation="refund")


def return_archive_tombstone(store,current,offer):
    reference=offer["returnOf"] if "returnOf" in offer else offer["retryOf"]["returnOf"]
    prior=existing(store.db,reference["id"],"export")
    from . import shared_ownership_trail as trail
    if prior is None or not trail.matches_export(prior["capsule"],reference):
        raise ValueError("v2 return prior export binding")
    if trail.historical(offer) and trail.verify(offer)[0]["capsule"]!=prior["capsule"]:
        raise ValueError("v2 historical return archived export binding")
    expected_role=None
    if "retryOf" in offer:
        refused=existing(store.db,offer["retryOf"]["id"],"refusal")
        if refused is None: raise ValueError("v2 retry return refusal missing")
        verify_retry_pair(refused,"import",offer,offer["targetScope"])
        expected_role=(event_generation(refused),"refusal")
        if latest_roles(events(store.db)).get(offer["subject"])!=expected_role:
            raise ValueError("v2 retry return refusal not latest")
    return departure_archive_tombstone(store,current,prior["capsule"],operation="return",expected_role=expected_role)


def refund_resident(master,key,pins,capsule,proof,repo,*,confirmation,now=None):
    """Restore the exact escrow only after a signed durable target refusal."""
    confirm(confirmation);body,o=cap.read_capsule(capsule,pins)
    cap.verify_refusal(capsule,proof,pins)
    def run(store,scope):
        enrollment=owner_scope(store,scope,key)
        if enrollment["owner"]!=o["source"] or enrollment["scope"]!=body["sourceScope"]:
            raise ValueError("v2 refund source scope")
        event=terminal_event("refund",capsule,proof,pins)
        old=existing(store.db,event["id"],"refund")
        if old is not None:
            if old!=event: raise ValueError("v2 refund replay conflict")
            return verify_terminal_event(old)
        prior=existing(store.db,o["id"],"export")
        if prior is None or prior["capsule"]!=capsule: raise ValueError("v2 refund source export missing")
        delivery=directory(store.root)/("v2-delivery-"+o["id"]+".json")
        if delivery.exists() or delivery.is_symlink(): raise ValueError("v2 refund already delivered")
        current=store.load()
        after=cap.credit(current,capsule,key,pins,enrollment["scope"],repo,now,returning=cap.is_return(o),refusal=proof,
                         refund_tombstone=refund_archive_tombstone(store,current,capsule))
        store.save(after,now=now,expected_head=current["snapshotId"],_v2_event=event)
        return proof
    return fence.with_stopped_active(master,run)
