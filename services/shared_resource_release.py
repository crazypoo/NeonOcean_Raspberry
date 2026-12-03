"""One-shot independent continuation after bilateral resource settlement.

Never remove quarantine or permit new sharing, administrative restore or OTA.
Use the existing external head checkpoint and exact pending-save replay.
"""
import hashlib
import json
from pathlib import Path
from . import shared_mineral_escrow as escrow, shared_independent_release as release
from . import shared_offline_apply as offline, shared_world_fence as fence
from . import shared_identity as keys, shared_contract as wire, shared_transaction as tx
from . import shared_migration_authority as authority, shared_settlement as settlement
from .shared_ledger_gate import require_inventory
from .world_store import validate

KIND="resource_independent_release"


def guard(root,db,envelope,*,replay=False,publication=False):
    body=envelope["body"]
    if (set(body)!={"version","kind","proposal","role","phase","head","digest","localPublic",
                     "peerPublic","settlement","holdDigest"} or type(body["version"]) is not int
            or body["version"]!=1 or body["kind"]!=KIND or body["role"] not in ("source","target")):
        raise ValueError("resource release schema")
    proposal=body["proposal"];source=proposal["source"]
    if type(source) is not int or source not in (0,1) or len(proposal["ends"])!=2:
        raise ValueError("resource release proposal")
    index=source if body["role"]=="source" else 1-source
    end=proposal["ends"][index];other=proposal["ends"][1-index]
    pub=bytes.fromhex(body["localPublic"]);peer=bytes.fromhex(body["peerPublic"])
    if wire.identity(pub)!=end["owner"] or wire.identity(peer)!=other["owner"] or end["owner"]==other["owner"]:
        raise ValueError("resource release identity")
    pins={end["owner"]:pub,other["owner"]:peer}
    release.verify_envelope(envelope,pub)
    path=release.location(root);seal=offline.seal_read(root)
    hold=settlement.private_read(path.with_name("hold.json"))
    if (seal!=escrow.marker(proposal,index)
            or release.verify_envelope(hold,pub)!={"version":1,"kind":"world_quarantine",
                "worldPathDigest":path.parent.name.removeprefix(".neonocean-shared-quarantine-"),"seal":seal}
            or hashlib.sha256(tx.canonical(hold)).hexdigest()!=body["holdDigest"]):
        raise ValueError("resource release hold binding")
    if settlement.private_read(path.with_name("mineral-settled.json"))!=body["settlement"]:
        raise ValueError("resource release settlement missing")
    evidence=escrow.verify_settlement(proposal,body["settlement"],pins)
    phase="debited" if index==source else "credited"
    receipt=evidence["debit" if index==source else "credit"]
    if body["phase"]!=phase or body["digest"]!=end["after"] or type(body["head"]) is not int or body["head"]<=end["head"]:
        raise ValueError("resource release terminal binding")
    fence.require_no_birth(db)
    if fence.read(db) is not None or db.execute("SELECT 1 FROM sqlite_master WHERE name IN (?,?)",(fence.APPLY_TABLE,"shared_resident_escrow_v2")).fetchone():
        raise ValueError("resource release conflicting authority")
    rows=db.execute("SELECT request,body,candidate,phase,prepared,receipt,peer,applied_head FROM "+escrow.TABLE+" LIMIT 2").fetchall()
    if len(rows)!=1: raise ValueError("resource release missing record")
    request,raw,candidate,actual_phase,prepared,local_receipt,remote,applied=rows[0]
    if (request!=proposal["request"] or raw!=tx.canonical(proposal) or actual_phase!=phase
            or local_receipt!=tx.canonical(receipt) or applied!=body["head"]
            or hashlib.sha256(candidate).hexdigest()!=end["after"]):
        raise ValueError("resource release local record")
    peer_proof=json.loads(remote)
    escrow.verify(proposal,"prepared" if index==source else "debited",peer_proof,pins)
    if index==source:
        if prepared is not None: raise ValueError("resource release unexpected prepared")
    else:
        escrow.verify(proposal,"prepared",json.loads(prepared),pins)
        if peer_proof!=evidence["debit"]: raise ValueError("resource release debit mismatch")
    decision=settlement.private_read(path.with_name("mineral-decision.json"))
    from . import shared_v2_capsule as cap
    if cap.verify(escrow.DOMAIN+"decision",decision,end["owner"],pins)!={"marker":seal,"phase":phase,"peer":peer_proof}:
        raise ValueError("resource release decision mismatch")
    if db.execute("SELECT value FROM metadata WHERE key=?",(release.KEY,)).fetchone()!=(tx.canonical(envelope).decode("ascii"),):
        raise ValueError("resource release database anchor")
    if db.execute("SELECT value FROM metadata WHERE key='migration_floor'").fetchone()!=(str(body["head"]),):
        raise ValueError("resource release floor")
    anchor=db.execute("SELECT payload,digest FROM snapshots WHERE id=?",(body["head"],)).fetchone()
    if not anchor or anchor!=(candidate,body["digest"]):
        raise ValueError("resource release retained snapshot")
    head=db.execute("SELECT id,payload,digest FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
    if not head or head[0]<body["head"] or hashlib.sha256(head[1]).hexdigest()!=head[2] or db.execute("SELECT value FROM metadata WHERE key='last_snapshot'").fetchone()!=(str(head[0]),):
        raise ValueError("resource release current head")
    data=json.loads(head[1])
    if validate(data)!=head[1]: raise ValueError("resource release payload")
    require_inventory(data)
    if publication:
        if head[0]!=body["head"] or head[2]!=body["digest"]:
            raise ValueError("resource release unpublished head changed")
        return body
    checkpoint=settlement.private_read(release.checkpoint_path(root))
    if not release.checkpoint_matches(checkpoint,envelope,head[0],head[2]):
        if not replay: raise ValueError("resource release latest head mismatch")
        pending=release.read_pending(root,checkpoint,envelope,head)
        if not release.checkpoint_matches(checkpoint,envelope,pending["head"],pending["digest"]):
            raise ValueError("resource release pending checkpoint")
        return body,pending
    return (body,None) if replay else body


def issue(master,request,key,pins,*,confirm):
    offline.require_confirmation(confirm)
    def run(store,scope):
        if release.present(store.root):
            body=release.guard(store.root,store.db)
            if body.get("kind")!=KIND or body["proposal"]["request"]!=request or body["localPublic"]!=keys.public_key(key).hex():
                raise ValueError("resource release replay conflict")
            return body
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            state=escrow.audit(store,scope,request,key,pins)
            if not state["settled"]: raise ValueError("resource release requires bilateral settlement")
            proposal=state["body"]
            index=escrow.owner_index(proposal,key,pins)
            end=proposal["ends"][index]
            current=escrow.exact(store,state["head"],end["after"])
            require_inventory(current["data"])
            path=release.location(store.root)
            hold=settlement.private_read(path.with_name("hold.json"))
            body={"version":1,"kind":KIND,"proposal":proposal,"role":state["role"],
                  "phase":state["phase"],"head":state["head"],"digest":end["after"],
                  "localPublic":keys.public_key(key).hex(),
                  "peerPublic":pins[proposal["ends"][1-index]["owner"]].hex(),
                  "settlement":state["settlement"],"holdDigest":hashlib.sha256(tx.canonical(hold)).hexdigest()}
            envelope=authority._signed(body,key)
            encoded=tx.canonical(envelope).decode("ascii")
            old=store.db.execute("SELECT value FROM metadata WHERE key=?",(release.KEY,)).fetchone()
            if old is not None and old!=(encoded,): raise ValueError("resource release anchor conflict")
            store.db.execute("INSERT OR REPLACE INTO metadata VALUES(?,?)",(release.KEY,encoded))
        return release.publish_terminal(store.root,store.db,envelope)
    return fence.with_stopped_active(master,run)
