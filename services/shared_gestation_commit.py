"""Durable, one-shot gestation reservation on two stopped-world owners.

The father commits first, then the mother reserves the one offspring slot.
Both records retain the same canonical parent/head/child identity and engine
readiness evidence. A commitment does not advance biological time or create
a live brood. The engine stays quarantined until native gestation integration.
"""
import json
from . import shared_birth_fence as birth, shared_world_fence as fence
from . import shared_offline_apply as offline, shared_settlement as settlement
from . import shared_v2_capsule as cap, capacity_contract as capacity
from .shared_transaction import canonical
from deployment.software_release import shared_external_fence

TABLE=fence.GESTATION_TABLE
DOMAIN="birth-gestation-commit-v1"


def context(store,scope,request,key,pins):
    value,owner,peer,local,remote=birth._evidence(store,scope,request,key,pins)
    if remote is None or offline.seal_read(store.root).get("externalQuarantine") is not True:
        raise ValueError("shared gestation requires dual fenced receipts")
    path=shared_external_fence(store.root).parent
    pair=settlement.private_read(path/"birth-engine-pair.json")
    if not isinstance(pair,dict) or set(pair)!={"version","proposalDigest","mother","father","gestationSeconds"} or pair["version"]!=1 or pair["proposalDigest"]!=value["digest"]:
        raise ValueError("shared gestation readiness pair")
    body=value["body"]
    role="mother" if body["mother"]["owner"]==owner else "father"
    if pair[role]!=settlement.private_read(path/"birth-engine-ready.json"):
        raise ValueError("shared gestation local readiness mismatch")
    for r in ("mother","father"):
        obs=birth.verify_engine_ready(value,r,pair[r],pins)
        if obs["check"]["gestationSeconds"]!=pair["gestationSeconds"]:
            raise ValueError("shared gestation duration mismatch")
    plan={"version":1,"request":request,"proposalDigest":value["digest"],
          "pairDigest":cap.hash_value(pair),"mother":body["mother"],"father":body["father"],
          "childUUID":body["childUUID"],"childOwner":body["childOwner"],
          "species":body["species"],"reservedOffspring":1,
          "gestationSeconds":pair["gestationSeconds"]}
    current=store.load()["data"]
    life=current["life"];residents=current["world"]["creatures"]
    if plan["childUUID"] in life["lineage"] or any(c["uuid"]==plan["childUUID"] for c in residents):
        raise ValueError("shared gestation child identity")
    if role=="mother":
        reserved=sum(int(x["count"]) for x in life["pairs"]+life["broods"])
        if not capacity.admits(len(residents),reserved,len(life["lineage"])):
            raise ValueError("shared gestation maternal capacity")
    return plan,role,path


def statement(plan,role,peer=None):
    return {"version":1,"request":plan["request"],"planDigest":cap.hash_value(plan),
            "role":role,"phase":"father_committed" if role=="father" else "mother_reserved",
            "peerDigest":None if peer is None else cap.hash_value(peer)}


def verify_father(plan,proof,pins):
    if cap.verify(DOMAIN,proof,plan["father"]["owner"],pins)!=statement(plan,"father"):
        raise ValueError("shared gestation father commitment mismatch")


def verify_mother(plan,proof,father,pins):
    verify_father(plan,father,pins)
    if cap.verify(DOMAIN,proof,plan["mother"]["owner"],pins)!=statement(plan,"mother",father):
        raise ValueError("shared gestation mother commitment mismatch")


def read_record(store,plan,role,path,pins):
    exists=store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(TABLE,)).fetchone()
    retained=path/"birth-gestation-decision.json"
    if not exists:
        # An external decision may precede a failed SQLite commit. Recovery
        # must reconstruct exactly that decision, never choose a new one.
        return None
    rows=store.db.execute("SELECT request,plan,role,proof,peer FROM "+TABLE+" LIMIT 2").fetchall()
    if len(rows)!=1: raise ValueError("shared gestation record count")
    request,raw,actual_role,proof,peer=rows[0]
    if request!=plan["request"] or raw!=canonical(plan) or actual_role!=role:
        raise ValueError("shared gestation record conflict")
    envelope=json.loads(proof);remote=json.loads(peer) if peer is not None else None
    if role=="father":
        verify_father(plan,envelope,pins)
        if remote is not None: verify_mother(plan,remote,envelope,pins)
        decision={"plan":plan,"local":envelope,"father":None}
    else:
        verify_mother(plan,envelope,remote,pins)
        decision={"plan":plan,"local":envelope,"father":remote}
    if proof!=canonical(envelope) or (remote is not None and peer!=canonical(remote)) or settlement.private_read(retained)!=decision:
        raise ValueError("shared gestation retained decision mismatch")
    if role=="father" and remote is not None:
        if settlement.private_read(path/"birth-gestation-ack.json")!=remote:
            raise ValueError("shared gestation retained acknowledgement mismatch")
    return envelope,remote


def status(plan,role,record):
    proof,remote=record if record is not None else (None,None)
    committed=proof is not None
    return {"plan":plan,"role":role,"state":("dual_committed" if remote is not None else
            "father_committed" if committed else "ready"),
            "localProof":proof,"peerProof":remote,"reservedOffspring":int(role=="mother" and committed),
            "gestationElapsed":0,"birthAllowed":False,"ecologyWrites":False,"resumeAllowed":False}


def commit(master,request,key,pins,father_proof=None,*,confirm):
    """Persist local commitment before returning its signature."""
    offline.require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            plan,role,path=context(store,scope,request,key,pins)
            if role=="father":
                if father_proof is not None: raise ValueError("shared gestation father peer unexpected")
            else:
                verify_father(plan,father_proof,pins)
            old=read_record(store,plan,role,path,pins)
            if old is not None:
                if role=="mother" and old[1]!=father_proof:
                    raise ValueError("shared gestation replay conflict")
                return status(plan,role,old)
            envelope=cap.signed(DOMAIN,statement(plan,role,father_proof),key)
            if role=="father": verify_father(plan,envelope,pins)
            else: verify_mother(plan,envelope,father_proof,pins)
            decision={"plan":plan,"local":envelope,"father":father_proof}
            # The immutable external record prevents a world-only rollback
            # from replacing the committed choice with a conflicting proof.
            settlement.put_once(path,"birth-gestation-decision.json",decision)
            store.db.execute("CREATE TABLE "+TABLE+"(request TEXT PRIMARY KEY,plan BLOB NOT NULL,role TEXT NOT NULL,proof BLOB NOT NULL,peer BLOB)")
            store.db.execute("INSERT INTO "+TABLE+" VALUES(?,?,?,?,?)",
                             (request,canonical(plan),role,canonical(envelope),
                              canonical(father_proof) if father_proof is not None else None))
            return status(plan,role,(envelope,father_proof))
    return fence.with_stopped_active(master,run)


def acknowledge(master,request,key,pins,mother_proof,*,confirm):
    offline.require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            plan,role,path=context(store,scope,request,key,pins)
            if role!="father": raise ValueError("shared gestation acknowledgement role")
            old=read_record(store,plan,role,path,pins)
            if old is None: raise ValueError("shared gestation father not committed")
            verify_mother(plan,mother_proof,old[0],pins)
            if old[1] is not None and old[1]!=mother_proof:
                raise ValueError("shared gestation acknowledgement conflict")
            settlement.put_once(path,"birth-gestation-ack.json",mother_proof)
            store.db.execute("UPDATE "+TABLE+" SET peer=? WHERE request=?",(canonical(mother_proof),request))
            return status(plan,role,(old[0],mother_proof))
    return fence.with_stopped_active(master,run)


def inspect(master,request,key,pins,*,confirm):
    offline.require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            plan,role,path=context(store,scope,request,key,pins)
            record=read_record(store,plan,role,path,pins)
            if record is None and (path/"birth-gestation-decision.json").exists():
                raise ValueError("shared gestation retained decision requires commit retry")
            return status(plan,role,record)
    return fence.with_stopped_active(master,run)
