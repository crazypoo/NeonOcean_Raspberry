"""Install a settled birth's exact terminal snapshot and resume independently.

Reuse the existing independent release envelope and save checkpoint protocol.
Do not remove quarantine, permit another shared transaction, or resume an
unfinished distributed gestation. Only a terminal, mutually acknowledged
outcome is eligible. The ordinary renderer can then run without lab flags.
"""
import hashlib
import json
import time
from . import shared_birth_outcome as outcome, shared_gestation_progress as progress
from . import shared_parent_reference as parent, shared_birth_identity as identity
from . import shared_world_fence as fence, shared_offline_apply as offline
from . import shared_independent_release as release, shared_migration_authority as authority
from . import shared_settlement as settlement, shared_identity as keys, shared_contract as wire
from . import shared_v2_capsule as cap, background_events, observe_growth, snapshot_delta
from .shared_transaction import canonical
from .shared_ledger_gate import require_inventory
from .world_store import validate, RETAIN

KIND="birth_independent_release"


def require_continuation(data,body):
    require_inventory(data)
    plan=body["plan"];child=plan["childUUID"]
    father=plan["father"]["uuid"];mother=plan["mother"]["uuid"]
    ids={c["uuid"] for c in data["world"]["creatures"]}
    lineage=data["life"]["lineage"]
    if any(b.get("sharedGestation") for b in data["life"]["broods"]):
        raise ValueError("shared birth release unfinished distributed brood")
    if body["role"]=="father":
        if child in ids or child in lineage or mother in ids:
            raise ValueError("shared birth release remote child ownership")
    elif father in ids:
        raise ValueError("shared birth release remote father ownership")
    elif body["outcome"]["body"]["progress"]["body"]["state"]=="lost":
        if child in ids or child in lineage: raise ValueError("shared birth release lost child")
    elif child in lineage:
        row=lineage[child]
        if row["parents"]!=[mother,father] or row["species_id"]!=plan["species"] or row["origin"]!="birth":
            raise ValueError("shared birth release child lineage changed")


def settled(db,plan,role,path,pins):
    rows=db.execute("SELECT request,role,outcome,ack FROM "+outcome.TABLE+" LIMIT 2").fetchall()
    if len(rows)!=1 or rows[0][:2]!=(plan["request"],role) or rows[0][3] is None:
        raise ValueError("shared birth release requires bilateral outcome")
    value=json.loads(rows[0][2]);ack=json.loads(rows[0][3])
    outcome.verify_ack(plan,value,ack,pins)
    if settlement.private_read(path/"birth-terminal-outcome.json")!=value or settlement.private_read(path/"birth-terminal-ack.json")!=ack:
        raise ValueError("shared birth release retained settlement mismatch")
    return value,ack


def terminal_data(store,plan,role,path,pins,value):
    current=store.load()["data"]
    if role=="father":
        return current
    terminal=outcome.local_terminal(store,plan,path,pins)
    if terminal!=value["body"]: raise ValueError("shared birth release terminal proof")
    raw=store.db.execute("SELECT payload FROM "+progress.TABLE+" WHERE request=?",(plan["request"],)).fetchone()[0]
    data=json.loads(raw)
    # Keep the current archive epoch and do not silently discard uncommitted
    # archives. A future multi-epoch executor can admit those separately.
    if data.get("archiveCandidates"):
        raise ValueError("shared birth release pending lineage archive")
    if "archiveEpoch" in current: data["archiveEpoch"]=current["archiveEpoch"]
    elif "archiveCandidates" in data:
        raise ValueError("shared birth release missing archive epoch")
    validate(data);require_inventory(data)
    return data


def guard(root,db,envelope,*,replay=False,publication=False):
    body=envelope["body"]
    if (set(body)!={"version","kind","plan","role","head","digest","localPublic","peerPublic","outcome","ack","holdDigest"}
            or type(body["version"]) is not int or body["version"]!=1 or body["kind"]!=KIND or body["role"] not in ("mother","father")):
        raise ValueError("shared birth release fields")
    plan=body["plan"];role=body["role"];other="father" if role=="mother" else "mother"
    proposal=identity.proposal(plan["request"],plan["mother"],plan["father"])
    if (plan["proposalDigest"]!=proposal["digest"] or plan["childUUID"]!=proposal["body"]["childUUID"]
            or plan["childOwner"]!=proposal["body"]["childOwner"] or plan["species"]!="humpback_whale"):
        raise ValueError("shared birth release plan")
    local=bytes.fromhex(body["localPublic"]);peer=bytes.fromhex(body["peerPublic"])
    if wire.identity(local)!=plan[role]["owner"] or wire.identity(peer)!=plan[other]["owner"]:
        raise ValueError("shared birth release identity")
    pins={plan[role]["owner"]:local,plan[other]["owner"]:peer}
    release.verify_envelope(envelope,local)
    path=release.location(root);seal=offline.seal_read(root);hold=settlement.private_read(path.with_name("hold.json"))
    end=plan[role]
    expected={"version":1,"kind":"shared_birth_fenced_v1","owner":end["owner"],"id":plan["request"],
              "head":end["revision"],"digest":end["headDigest"],"proposalDigest":plan["proposalDigest"],
              "epoch":end["epoch"],"externalQuarantine":True}
    if (seal!=expected or release.verify_envelope(hold,local)!={"version":1,"kind":"world_quarantine",
            "worldPathDigest":path.parent.name.removeprefix(".neonocean-shared-quarantine-"),"seal":seal}
            or body["holdDigest"]!=cap.hash_value(hold)):
        raise ValueError("shared birth release quarantine binding")
    fence.require_no_apply(db)
    if fence.read(db) is not None or db.execute("SELECT 1 FROM sqlite_master WHERE name='shared_resident_escrow_v2'").fetchone():
        raise ValueError("shared birth release conflicting authority")
    if settled(db,plan,role,path.parent,pins)!=(body["outcome"],body["ack"]):
        raise ValueError("shared birth release settlement")
    if (type(body["head"]) is not int or body["head"]<end["revision"] or not wire.hex64(body["digest"])
            or (role=="father" and (body["head"]!=end["revision"] or body["digest"]!=end["headDigest"]))
            or (role=="mother" and body["head"]<=end["revision"])):
        raise ValueError("shared birth release head binding")
    if db.execute("SELECT value FROM metadata WHERE key=?",(release.KEY,)).fetchone()!=(canonical(envelope).decode("ascii"),) or db.execute("SELECT value FROM metadata WHERE key='migration_floor'").fetchone()!=(str(body["head"]),):
        raise ValueError("shared birth release anchor metadata")
    anchor=db.execute("SELECT payload,digest FROM snapshots WHERE id=?",(body["head"],)).fetchone()
    if not anchor or anchor[1]!=body["digest"] or hashlib.sha256(anchor[0]).hexdigest()!=anchor[1]:
        raise ValueError("shared birth release retained snapshot")
    data=json.loads(anchor[0])
    if role=="mother":
        rows=db.execute("SELECT request,payload,receipt FROM "+progress.TABLE+" LIMIT 2").fetchall()
        if len(rows)!=1 or rows[0][0]!=plan["request"]: raise ValueError("shared birth release missing progress")
        terminal=json.loads(rows[0][1]);receipt=json.loads(rows[0][2])
        verified=progress.verify_record(terminal,receipt,plan,pins)
        ext=progress.read_external(path.with_name("birth-gestation-progress.json"),plan,pins)
        if (ext!={"data":terminal,"receipt":receipt} or receipt!=body["outcome"]["body"]["progress"]
                or outcome.project(terminal,plan,verified["state"])!=body["outcome"]["body"]["child"]):
            raise ValueError("shared birth release terminal progress")
        # Only archiveEpoch is assigned by the authoritative store.
        if "archiveEpoch" in data: terminal["archiveEpoch"]=data["archiveEpoch"]
        if validate(terminal)!=anchor[0]: raise ValueError("shared birth release promoted payload mismatch")
    require_continuation(data,body)
    head=db.execute("SELECT id,payload,digest FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
    if not head or head[0]<body["head"] or hashlib.sha256(head[1]).hexdigest()!=head[2] or db.execute("SELECT value FROM metadata WHERE key='last_snapshot'").fetchone()!=(str(head[0]),):
        raise ValueError("shared birth release latest head")
    current=json.loads(head[1])
    if validate(current)!=head[1]: raise ValueError("shared birth release current payload")
    require_continuation(current,body)
    if publication:
        if head[0]!=body["head"] or head[2]!=body["digest"]:
            raise ValueError("shared birth release unpublished head changed")
        return body
    checkpoint=settlement.private_read(release.checkpoint_path(root))
    if not release.checkpoint_matches(checkpoint,envelope,head[0],head[2]):
        if not replay: raise ValueError("shared birth release external head mismatch")
        pending=release.read_pending(root,checkpoint,envelope,head)
        if not release.checkpoint_matches(checkpoint,envelope,pending["head"],pending["digest"]):
            raise ValueError("shared birth release pending checkpoint")
        return body,pending
    return (body,None) if replay else body


def issue(master,request,key,pins,*,confirm):
    offline.require_confirmation(confirm)
    def run(store,scope):
        root=store.root;path=release.location(root)
        if release.present(root):
            body=release.guard(root,store.db)
            if body.get("kind")!=KIND or body["plan"]["request"]!=request or body["localPublic"]!=keys.public_key(key).hex():
                raise ValueError("shared birth release conflict")
            return body
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            old=store.db.execute("SELECT value FROM metadata WHERE key=?",(release.KEY,)).fetchone()
            if old is not None:
                envelope=json.loads(old[0]);body=release.verify_envelope(envelope,keys.public_key(key))
                if body.get("kind")!=KIND or body["plan"]["request"]!=request:
                    raise ValueError("shared birth release recovery conflict")
                end=body["plan"][body["role"]]
                if end["epoch"]!=fence.maintenance_epoch(scope,end["owner"]) or body["localPublic"]!=keys.public_key(key).hex():
                    raise ValueError("shared birth release recovery identity")
            else:
                plan,role,_,_=parent.committed(store,scope,request,key,pins)
                value,ack=settled(store.db,plan,role,path.parent,pins)
                data=terminal_data(store,plan,role,path.parent,pins,value)
                raw=validate(data);digest=hashlib.sha256(raw).hexdigest()
                sid=plan[role]["revision"]
                if role=="mother":
                    stamp=time.time()
                    sid=store.db.execute("INSERT INTO snapshots(saved_at,payload,digest) VALUES(?,?,?)",(stamp,raw,digest)).lastrowid
                    background_events.append(store.db,data,sid)
                    observe_growth.append(store.db,data,sid,stamp)
                    store.db.execute("INSERT OR REPLACE INTO metadata VALUES('last_snapshot',?)",(str(sid),))
                    store.db.execute("DELETE FROM snapshots WHERE id NOT IN (SELECT id FROM snapshots ORDER BY id DESC LIMIT ?)",(RETAIN,))
                    snapshot_delta.prune(store.db)
                other="father" if role=="mother" else "mother"
                body={"version":1,"kind":KIND,"plan":plan,"role":role,"head":sid,"digest":digest,
                      "localPublic":keys.public_key(key).hex(),"peerPublic":pins[plan[other]["owner"]].hex(),
                      "outcome":value,"ack":ack,"holdDigest":cap.hash_value(settlement.private_read(path.with_name("hold.json")))}
                require_continuation(data,body)
                envelope=authority._signed(body,key)
                store.db.execute("INSERT INTO metadata VALUES(?,?)",(release.KEY,canonical(envelope).decode("ascii")))
                store.db.execute("INSERT OR REPLACE INTO metadata VALUES('migration_floor',?)",(str(sid),))
        # After local commit, recover a crash without inserting a second
        # snapshot. Keep the external hold permanently; normal start remains denied.
        return publish_committed(root,store.db,envelope)
    return fence.with_stopped_active(master,run)


def publish_committed(root,db,envelope):
    return release.publish_terminal(root,db,envelope)


def recover_publication(root):
    # Compatibility entry point retained for existing callers.
    return release.recover_terminal_publication(root)


def settle_and_release(master,request,key,pins,terminal,*,role,confirm,ack=None):
    """Complete the local half of a stopped-world terminal birth exchange.

    Father receives the signed maternal outcome, durably acknowledges it,
    and may independently resume. Mother must receive that acknowledgement
    before publishing her release. A retry after local publication uses the
    retained signed permit, even if normal simulation has advanced.
    This API does not discover peers or grant live distributed authority.
    """
    offline.require_confirmation(confirm)
    if role not in ("mother","father") or (role=="mother" and ack is None) or (role=="father" and ack is not None):
        raise ValueError("shared birth terminal exchange role")
    public=keys.public_key(key).hex()

    def check(body):
        if (body.get("kind")!=KIND or body["plan"]["request"]!=request
                or body["role"]!=role or body["localPublic"]!=public
                or body["outcome"]!=terminal or (ack is not None and body["ack"]!=ack)):
            raise ValueError("shared birth terminal exchange conflict")
        return body

    def existing(store,scope):
        with store.db:
            store.db.execute("BEGIN")
            if release.present(store.root):
                return check(release.guard(store.root,store.db))
            envelope=release.unpublished_terminal(store.root,store.db)
            return check(envelope["body"]) if envelope is not None else None

    previous=fence.with_stopped_active(master,existing)
    if previous is None:
        if role=="father":
            recorded=outcome.accept(master,request,key,pins,terminal,confirm=confirm)
        else:
            recorded=outcome.export(master,request,key,pins,confirm=confirm,ack=ack,expected_terminal=terminal)
        if not recorded["settled"] or recorded["outcome"]!=terminal or (ack is not None and recorded["ack"]!=ack):
            raise ValueError("shared birth terminal exchange not settled")
    body=check(issue(master,request,key,pins,confirm=confirm))
    return {"role":role,"outcome":body["outcome"],"ack":body["ack"],
            "head":body["head"],"digest":body["digest"],
            "settled":True,"resumeAllowed":True,"ecologyWrites":False}
