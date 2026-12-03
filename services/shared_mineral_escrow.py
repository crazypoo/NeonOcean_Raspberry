"""One-shot, explicitly disposable mineral and water-column stock escrow.
No live network API. Independent continuation requires a separate signed permit.

Both owners independently recompute exact candidate snapshots under their
engine locks. External quarantine and immutable decision survive a world-only
rollback. Never release a proof before the corresponding SQLite commit.
"""
import hashlib
import json
import time
from pathlib import Path
from . import shared_boundary_flux as flux, shared_world_fence as fence
from . import shared_offline_apply as offline, shared_migration_authority as authority
from . import shared_settlement as settlement, shared_v2_capsule as cap
from . import shared_identity as keys, shared_contract as wire, shared_transaction as tx
from . import background_events, observe_growth, snapshot_delta
from .shared_transfer_plan import hash_snapshot
from .world_store import validate, RETAIN
from deployment.software_release import shared_external_fence

TABLE=fence.MINERAL_TABLE
DOMAIN="mineral-escrow-v1-"


def proposal(left,right,repo,flow,dt,*,owners,epochs,request,now=None,stock_requests=None,detritus_index=None,detritus_indices=None):
    if (not isinstance(owners,(list,tuple)) or not isinstance(epochs,(list,tuple))
            or len(owners)!=2 or len(epochs)!=2 or owners[0]==owners[1]
            or not all(wire.hex64(x) for x in (*owners,*epochs,request))):
        raise ValueError("mineral escrow identity")
    if sum(v is not None for v in (stock_requests,detritus_index,detritus_indices))>1:
        raise ValueError("resource escrow ambiguous kind")
    if detritus_index is not None or detritus_indices is not None:
        from . import shared_detritus_plan as detritus
        if type(flow) not in (int,float) or flow not in (-1,1) or type(dt) not in (int,float) or dt!=0:
            raise ValueError("detritus escrow direction")
        src,dst=(left,right) if flow>0 else (right,left)
        if detritus_indices is None:
            moved=detritus.prepare(src,dst,detritus_index,repo,source_index=0 if flow>0 else 1,now=now)
        else:
            moved=detritus.prepare_batch(src,dst,detritus_indices,repo,source_index=0 if flow>0 else 1,now=now)
        x,y=moved["sourceAfter"],moved["targetAfter"]
        p={"leftAfter":x if flow>0 else y,"rightAfter":y if flow>0 else x}
        mass=moved["moved"]
        extra=({"resourceKind":"organic_particle","particle":moved["particle"]} if detritus_indices is None else
               {"resourceKind":"organic_particle_batch","particles":moved["particles"]})
    elif stock_requests is None:
        p=flux.prepare(left,right,repo,flow,dt,now=now)
        mass=p["movedMineralMass"]
        extra={}
    else:
        from . import shared_stock_plan as stock
        if type(flow) not in (int,float) or flow not in (-1,1) or type(dt) not in (int,float) or dt!=0:
            raise ValueError("stock escrow direction")
        src,dst=(left,right) if flow>0 else (right,left)
        moved=stock.prepare(src,dst,stock_requests,repo,now=now)
        x,y=moved["sourceAfter"],moved["targetAfter"]
        p={"leftAfter":x if flow>0 else y,"rightAfter":y if flow>0 else x}
        mass=moved["moved"]
        extra={"resourceKind":"water_column_stock","receipts":moved["receipts"]}
    if mass<=0:
        raise ValueError("mineral escrow empty transfer")
    body={"version":1,"request":request,"source":0 if flow>0 else 1,
          "mass":mass,"ends":[],**extra}
    candidates=[]
    for i,(label,snap) in enumerate((("left",left),("right",right))):
        candidate=p[label+"After"]
        if snap["data"].get("archiveCandidates"):
            raise ValueError("mineral escrow pending archive")
        body["ends"].append({"owner":owners[i],"epoch":epochs[i],
            "head":snap["snapshotId"],"before":hash_snapshot(snap["data"]),
            "after":hash_snapshot(candidate)})
        candidates.append(candidate)
    return body,candidates


def owner_index(body,key,pins):
    owner=wire.identity(keys.public_key(key))
    ids=[end["owner"] for end in body["ends"]]
    if len(set(ids))!=2 or owner not in ids:
        raise ValueError("mineral escrow owner")
    for uid in ids:
        pub=pins.get(uid)
        if not isinstance(pub,bytes) or wire.identity(pub)!=uid:
            raise ValueError("mineral escrow pin")
    return ids.index(owner)


def proof_body(body,phase):
    return {"request":body["request"],"proposalDigest":cap.hash_value(body),"phase":phase}


def sign(body,phase,key):
    return cap.signed(DOMAIN+phase,proof_body(body,phase),key)


def verify(body,phase,proof,pins):
    if phase not in ("prepared","debited","credited"):
        raise ValueError("mineral escrow proof phase")
    index=body["source"] if phase=="debited" else 1-body["source"]
    if cap.verify(DOMAIN+phase,proof,body["ends"][index]["owner"],pins)!=proof_body(body,phase):
        raise ValueError("mineral escrow proof binding")


def marker(body,index):
    end=body["ends"][index]
    return {"version":1,"kind":DOMAIN,"request":body["request"],"owner":end["owner"],
            "epoch":end["epoch"],"head":end["head"],"digest":end["before"],
            "after":end["after"],"proposalDigest":cap.hash_value(body)}


def exact(store,head,digest):
    current=store.load()
    if (not current or current["recovered"] or current["snapshotId"]!=head
            or current["headSnapshotId"]!=head or hash_snapshot(current["data"])!=digest):
        raise ValueError("mineral escrow head mismatch")
    return current


def stage(master,left,right,repo,flow,dt,key,pins,*,owners,epochs,request,confirm,now=None,stock_requests=None,detritus_index=None,detritus_indices=None):
    offline.require_confirmation(confirm)
    body,candidates=proposal(left,right,repo,flow,dt,owners=owners,epochs=epochs,request=request,now=now,stock_requests=stock_requests,detritus_index=detritus_index,detritus_indices=detritus_indices)
    index=owner_index(body,key,pins)
    end=body["ends"][index]
    seal=marker(body,index)
    raw=validate(candidates[index])
    def run(store,scope):
        if fence.maintenance_epoch(scope,end["owner"])!=end["epoch"]:
            raise ValueError("mineral escrow epoch")
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            current=exact(store,end["head"],end["before"])
            # Substitute the actual local head, never the supplied copy.
            args=[left,right];args[index]=current
            actual,outputs=proposal(*args,repo,flow,dt,owners=owners,epochs=epochs,request=request,now=now,stock_requests=stock_requests,detritus_index=detritus_index,detritus_indices=detritus_indices)
            if actual!=body or validate(outputs[index])!=raw:
                raise ValueError("mineral escrow proposal mismatch")
            path=Path(store.root)/fence.SEAL
            if path.exists() or path.is_symlink():
                saved=record(store,scope,key,pins,request)
                if saved[0]!=body or saved[1]!=index or saved[2]!=raw or saved[3]!="staged":
                    raise ValueError("mineral escrow stage conflict")
                return saved[4]
            fence.require_unsealed(store.root)
            fence.require_unreserved(store.db)
            authority.hold(store.root,seal,key,create=True)
            offline.seal_create(store.root,seal)
            prepared=sign(body,"prepared",key) if index!=body["source"] else None
            if prepared is not None: verify(body,"prepared",prepared,pins)
            store.db.execute("CREATE TABLE "+TABLE+"(request TEXT PRIMARY KEY,body BLOB NOT NULL,candidate BLOB NOT NULL,phase TEXT NOT NULL,prepared BLOB,receipt BLOB,peer BLOB,applied_head INTEGER)")
            store.db.execute("INSERT INTO "+TABLE+" VALUES(?,?,?,'staged',?,NULL,NULL,NULL)",
                             (request,tx.canonical(body),raw,tx.canonical(prepared) if prepared else None))
            return prepared
    prepared=fence.with_stopped_active(master,run)
    return {"body":body,"prepared":prepared,"quarantined":True,"ecologyWrites":False}


def record(store,scope,key,pins,request):
    if not wire.hex64(request): raise ValueError("mineral escrow request")
    if not store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(TABLE,)).fetchone():
        raise ValueError("mineral escrow record missing")
    rows=store.db.execute("SELECT request,body,candidate,phase,prepared,receipt,peer,applied_head FROM "+TABLE+" LIMIT 2").fetchall()
    if len(rows)!=1 or rows[0][0]!=request:
        raise ValueError("mineral escrow record conflict")
    _,raw,candidate,phase,prepared,receipt,peer,head=rows[0]
    body=json.loads(raw)
    if tx.canonical(body)!=raw or body["request"]!=request:
        raise ValueError("mineral escrow record integrity")
    index=owner_index(body,key,pins)
    end=body["ends"][index]
    seal=marker(body,index)
    if (fence.maintenance_epoch(scope,end["owner"])!=end["epoch"]
            or offline.seal_read(store.root)!=seal):
        raise ValueError("mineral escrow seal binding")
    authority.hold(store.root,seal,key,create=False)
    data=json.loads(candidate)
    if validate(data)!=candidate or hash_snapshot(data)!=end["after"]:
        raise ValueError("mineral escrow candidate integrity")
    from .shared_ledger_gate import require_inventory
    require_inventory(data)
    prepared=json.loads(prepared) if prepared else None
    if index==body["source"]:
        if prepared is not None: raise ValueError("mineral escrow source prepared conflict")
    else: verify(body,"prepared",prepared,pins)
    return body,index,candidate,phase,prepared,receipt,peer,head


def apply(master,request,key,pins,peer_proof,*,confirm):
    offline.require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            body,index,raw,phase,prepared,receipt,peer,head=record(store,scope,key,pins,request)
            source=index==body["source"]
            outcome="debited" if source else "credited"
            verify(body,"prepared" if source else "debited",peer_proof,pins)
            end=body["ends"][index]
            decision=cap.signed(DOMAIN+"decision",{"marker":marker(body,index),
                          "phase":outcome,"peer":peer_proof},key)
            root=shared_external_fence(store.root).parent
            if phase==outcome:
                if peer!=tx.canonical(peer_proof) or receipt is None:
                    raise ValueError("mineral escrow replay conflict")
                if settlement.private_read(root/"mineral-decision.json")!=decision:
                    raise ValueError("mineral escrow retained decision mismatch")
                exact(store,head,end["after"])
                if store.db.execute("SELECT value FROM metadata WHERE key='migration_floor'").fetchone()!=(str(head),):
                    raise ValueError("mineral escrow floor mismatch")
                result=json.loads(receipt);verify(body,outcome,result,pins)
                return {"phase":phase,"receipt":result,"head":head,"quarantined":True}
            if phase!="staged" or any(v is not None for v in (receipt,peer,head)):
                raise ValueError("mineral escrow phase conflict")
            exact(store,end["head"],end["before"])
            # Crash before commit allows only the same immutable decision.
            settlement.put_once(root,"mineral-decision.json",decision)
            stamp=time.time();data=json.loads(raw);digest=hashlib.sha256(raw).hexdigest()
            sid=store.db.execute("INSERT INTO snapshots(saved_at,payload,digest) VALUES(?,?,?)",(stamp,raw,digest)).lastrowid
            background_events.append(store.db,data,sid)
            observe_growth.append(store.db,data,sid,stamp)
            for name in ("last_snapshot","migration_floor"):
                store.db.execute("INSERT OR REPLACE INTO metadata VALUES(?,?)",(name,str(sid)))
            store.db.execute("DELETE FROM snapshots WHERE id NOT IN (SELECT id FROM snapshots ORDER BY id DESC LIMIT ?)",(RETAIN,))
            snapshot_delta.prune(store.db)
            result=sign(body,outcome,key);verify(body,outcome,result,pins)
            store.db.execute("UPDATE "+TABLE+" SET phase=?,receipt=?,peer=?,applied_head=? WHERE request=?",
                             (outcome,tx.canonical(result),tx.canonical(peer_proof),sid,request))
            exact(store,sid,end["after"])
        return {"phase":outcome,"receipt":result,"head":sid,"quarantined":True}
    return fence.with_stopped_active(master,run)


def retained_decision(store,body,index,key,pins):
    path=shared_external_fence(store.root).parent/"mineral-decision.json"
    try:
        envelope=settlement.private_read(path)
    except FileNotFoundError:
        return None
    end=body["ends"][index]
    value=cap.verify(DOMAIN+"decision",envelope,end["owner"],pins)
    phase="debited" if index==body["source"] else "credited"
    if (not isinstance(value,dict) or set(value)!={"marker","phase","peer"}
            or value["marker"]!=marker(body,index) or value["phase"]!=phase):
        raise ValueError("mineral escrow retained decision mismatch")
    verify(body,"prepared" if phase=="debited" else "debited",value["peer"],pins)
    return value


def settlement_proof(body,debit,credit,key):
    statement={"request":body["request"],"proposalDigest":cap.hash_value(body),
               "debit":debit,"credit":credit}
    return cap.signed(DOMAIN+"settled",statement,key)


def verify_settlement(body,envelope,pins):
    value=cap.verify(DOMAIN+"settled",envelope,body["ends"][body["source"]]["owner"],pins)
    if (not isinstance(value,dict) or set(value)!={"request","proposalDigest","debit","credit"}
            or value["request"]!=body["request"] or value["proposalDigest"]!=cap.hash_value(body)):
        raise ValueError("mineral escrow settlement binding")
    verify(body,"debited",value["debit"],pins)
    verify(body,"credited",value["credit"],pins)
    return value


def audit(store,scope,request,key,pins):
    body,index,raw,phase,prepared,receipt,peer,head=record(store,scope,key,pins,request)
    end=body["ends"][index]
    source=index==body["source"]
    outcome="debited" if source else "credited"
    decision=retained_decision(store,body,index,key,pins)
    root=shared_external_fence(store.root).parent
    terminal=root/"mineral-settled.json"
    acknowledged=None
    result=None
    if phase=="staged":
        if any(v is not None for v in (receipt,peer,head)):
            raise ValueError("mineral escrow staged evidence conflict")
        exact(store,end["head"],end["before"])
        if terminal.exists() or terminal.is_symlink():
            raise ValueError("mineral escrow settlement ahead of local head")
    elif phase==outcome:
        if decision is None or peer!=tx.canonical(decision["peer"]) or receipt is None:
            raise ValueError("mineral escrow committed decision mismatch")
        exact(store,head,end["after"])
        if store.db.execute("SELECT value FROM metadata WHERE key='migration_floor'").fetchone()!=(str(head),):
            raise ValueError("mineral escrow floor mismatch")
        result=json.loads(receipt)
        verify(body,phase,result,pins)
        if terminal.exists() or terminal.is_symlink():
            acknowledged=settlement.private_read(terminal)
            evidence=verify_settlement(body,acknowledged,pins)
            if (source and evidence["debit"]!=result) or (not source and
                    (evidence["credit"]!=result or evidence["debit"]!=decision["peer"])):
                raise ValueError("mineral escrow settlement local receipt mismatch")
    else:
        raise ValueError("mineral escrow phase conflict")
    return {"body":body,"role":"source" if source else "target","phase":phase,
            "prepared":prepared,"receipt":result,"head":end["head"] if head is None else head,
            "pendingDecision":decision if phase=="staged" else None,
            "settlement":acknowledged,"settled":acknowledged is not None,
            "quarantined":True,"resumeAllowed":False}


def inspect(master,request,key,pins,*,confirm):
    """Audit local head, external decision and retained proofs without mutation."""
    offline.require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            return audit(store,scope,request,key,pins)
    return fence.with_stopped_active(master,run)


def recover(master,request,key,pins,*,confirm):
    """Retry only an already retained, authenticated decision.

    No new remote input, deadline inference or unilateral resource refund.
    apply reacquires the locks and independently rechecks all evidence.
    """
    state=inspect(master,request,key,pins,confirm=confirm)
    decision=state["pendingDecision"]
    if decision is not None:
        apply(master,request,key,pins,decision["peer"],confirm=confirm)
        return inspect(master,request,key,pins,confirm=confirm)
    return state


def settle(master,request,key,pins,peer_proof,*,confirm):
    """Source retains target credit then target retains source acknowledgement.

    This closes the signed evidence exchange, not native restore or release.
    Both local worlds stay sealed even after settlement.
    """
    offline.require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            state=audit(store,scope,request,key,pins)
            body=state["body"]
            source=state["role"]=="source"
            if state["phase"]!=("debited" if source else "credited"):
                raise ValueError("mineral escrow settlement requires committed local head")
            if source:
                verify(body,"credited",peer_proof,pins)
                acknowledgement=settlement_proof(body,state["receipt"],peer_proof,key)
                verify_settlement(body,acknowledgement,pins)
            else:
                acknowledgement=peer_proof
                evidence=verify_settlement(body,acknowledgement,pins)
                decision=retained_decision(store,body,1-body["source"],key,pins)
                if evidence["credit"]!=state["receipt"] or evidence["debit"]!=decision["peer"]:
                    raise ValueError("mineral escrow settlement local receipt mismatch")
            root=shared_external_fence(store.root).parent
            settlement.put_once(root,"mineral-settled.json",acknowledgement)
            return audit(store,scope,request,key,pins)
    return fence.with_stopped_active(master,run)


def stage_stock(master,left,right,repo,requests,key,pins,*,source_index,owners,epochs,request,confirm,now=None):
    """Typed stock batch, mutually exclusive with mineral escrow."""
    if type(source_index) is not int or source_index not in (0,1):
        raise ValueError("stock escrow source index")
    if not isinstance(requests,list):
        raise ValueError("stock escrow requests")
    return stage(master,left,right,repo,1 if source_index==0 else -1,0,key,pins,
                 owners=owners,epochs=epochs,request=request,confirm=confirm,now=now,
                 stock_requests=requests)


def stage_detritus(master,left,right,repo,index,key,pins,*,source_index,owners,epochs,request,confirm,now=None):
    if type(source_index) is not int or source_index not in (0,1) or type(index) is not int:
        raise ValueError("detritus escrow identity")
    return stage(master,left,right,repo,1 if source_index==0 else -1,0,key,pins,
                 owners=owners,epochs=epochs,request=request,confirm=confirm,now=now,detritus_index=index)


def stage_detritus_batch(master,left,right,repo,indices,key,pins,*,source_index,owners,epochs,request,confirm,now=None):
    if type(source_index) is not int or source_index not in (0,1) or not isinstance(indices,list):
        raise ValueError("detritus escrow batch identity")
    return stage(master,left,right,repo,1 if source_index==0 else -1,0,key,pins,
                 owners=owners,epochs=epochs,request=request,confirm=confirm,now=now,detritus_indices=indices)
