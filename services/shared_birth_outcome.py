"""Signed terminal outcomes for sealed cross-owner gestation.
The paternal reference is not a local lineage node or resident.
"""
import json
import math
from . import shared_parent_reference as parent, shared_gestation_progress as progress
from . import shared_world_fence as fence, shared_offline_apply as offline
from . import shared_settlement as settlement, shared_v2_capsule as cap
from . import evolution_contract as genetics, shared_contract as wire
from .shared_transaction import canonical

DOMAIN="birth-outcome-v1"
ACK="birth-outcome-ack-v1"
TABLE=fence.BIRTH_OUTCOME_TABLE


def project(data,plan,state):
    child=plan["childUUID"];mother=plan["mother"]["uuid"];father=plan["father"]["uuid"]
    life=data["life"]
    if progress.held(data,child) is not None or father in life["lineage"] or any(c["uuid"]==father for c in data["world"]["creatures"]):
        raise ValueError("shared birth outcome ownership")
    row=life["lineage"].get(child)
    calves=[c for c in data["world"]["creatures"] if c["uuid"]==child]
    if state=="born":
        if (not isinstance(row,dict) or len(calves)!=1 or row.get("uuid")!=child
                or row.get("species_id")!=plan["species"] or row.get("parents")!=[mother,father]
                or row.get("death_at") is not None or row.get("removed_at") is not None
                or row.get("origin")!="birth" or child not in life["lineage"][mother]["children"]):
            raise ValueError("shared birth outcome lineage")
        calf=calves[0];genome=genetics.exact_genome(row,"genome")
        if (not genetics.valid_genome(genome) or genome!=genetics.exact_genome(calf,"genome")
                or calf["parents"]!=row["parents"] or calf["generation"]!=row["generation"]
                or calf["spec"]["id"]!=plan["species"]):
            raise ValueError("shared birth outcome calf")
        return {"uuid":child,"parents":[mother,father],"species":plan["species"],
                "generation":row["generation"],"sex":row["sex"],"genome":genome,"bornAt":row["born_at"]}
    if state=="lost":
        carrier=life["lineage"].get(mother,{})
        if row is not None or calves:
            raise ValueError("shared birth outcome lost child exists")
        if progress.blocked_loss(data,plan) is not None:
            if carrier.get("death_at") is not None or carrier.get("removed_at") is not None:
                raise ValueError("shared birth outcome blocked carrier identity")
            return None
        if carrier.get("death_at") is None or any(c["uuid"]==mother for c in data["world"]["creatures"]) or not any(e.get("type")=="creature.life.brood_loss" and e.get("parents")==[mother,father] for e in life.get("events",[])):
            raise ValueError("shared birth outcome lost carrier")
        return None
    raise ValueError("shared birth outcome nonterminal")


def verify(plan,envelope,pins):
    body=cap.verify(DOMAIN,envelope,plan["childOwner"],pins)
    if not isinstance(body,dict) or set(body)!={"version","request","planDigest","childUUID","childOwner","progress","child"} or type(body["version"]) is not int or body["version"]!=1 or any(body[k]!=v for k,v in {"request":plan["request"],"planDigest":cap.hash_value(plan),"childUUID":plan["childUUID"],"childOwner":plan["childOwner"]}.items()):
        raise ValueError("shared birth outcome binding")
    receipt=cap.verify(progress.DOMAIN,body["progress"],plan["childOwner"],pins)
    if (not isinstance(receipt,dict) or set(receipt)!={"version","request","planDigest","childUUID","sequence","previousDigest","snapshotDigest","ticks","state","remaining"}
            or receipt["version"]!=1 or any(receipt[k]!=body[k] for k in ("request","planDigest","childUUID"))
            or type(receipt["sequence"]) is not int or receipt["sequence"]<1 or type(receipt["ticks"]) is not int or not 30<=receipt["ticks"]<=300
            or not wire.hex64(receipt["previousDigest"]) or not wire.hex64(receipt["snapshotDigest"])):
        raise ValueError("shared birth outcome terminal receipt")
    c=body["child"]
    if receipt["state"]=="born":
        if (receipt["remaining"]!=0 or not isinstance(c,dict) or set(c)!={"uuid","parents","species","generation","sex","genome","bornAt"}
                or c["uuid"]!=plan["childUUID"] or c["parents"]!=[plan["mother"]["uuid"],plan["father"]["uuid"]]
                or c["species"]!=plan["species"] or not genetics.generation(c["generation"],1)
                or c["sex"] not in ("male","female") or not genetics.valid_genome(c["genome"])
                or type(c["bornAt"]) not in (int,float) or not math.isfinite(c["bornAt"]) or c["bornAt"]<0):
            raise ValueError("shared birth outcome child reference")
    elif receipt["state"]!="lost" or receipt["remaining"] is not None or c is not None:
        raise ValueError("shared birth outcome terminal state")
    return body


def statement(plan,outcome):
    return {"version":1,"request":plan["request"],"planDigest":cap.hash_value(plan),
            "outcomeDigest":cap.hash_value(outcome),"childUUID":plan["childUUID"],
            "father":plan["father"]["uuid"],"state":outcome["body"]["progress"]["body"]["state"]}


def verify_ack(plan,outcome,ack,pins):
    verify(plan,outcome,pins)
    if cap.verify(ACK,ack,plan["father"]["owner"],pins)!=statement(plan,outcome):
        raise ValueError("shared birth outcome acknowledgement")


def local_terminal(store,plan,path,pins):
    rows=store.db.execute("SELECT request,payload,receipt FROM "+progress.TABLE+" LIMIT 2").fetchall()
    if len(rows)!=1 or rows[0][0]!=plan["request"]: raise ValueError("shared birth outcome progress record")
    data=json.loads(rows[0][1]);receipt=json.loads(rows[0][2])
    body=progress.verify_record(data,receipt,plan,pins)
    external=progress.read_external(path/"birth-gestation-progress.json",plan,pins)
    if external!={"data":data,"receipt":receipt} or body["state"] not in ("born","lost"):
        raise ValueError("shared birth outcome terminal checkpoint")
    return {"version":1,"request":plan["request"],"planDigest":cap.hash_value(plan),
            "childUUID":plan["childUUID"],"childOwner":plan["childOwner"],"progress":receipt,
            "child":project(data,plan,body["state"])}


def record(store,path,plan,role,outcome,ack,pins):
    verify(plan,outcome,pins)
    if ack is not None: verify_ack(plan,outcome,ack,pins)
    exists=store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(TABLE,)).fetchone()
    if exists:
        rows=store.db.execute("SELECT request,role,outcome,ack FROM "+TABLE+" LIMIT 2").fetchall()
        if len(rows)!=1 or rows[0][:3]!=(plan["request"],role,canonical(outcome)):
            raise ValueError("shared birth outcome record conflict")
        old=rows[0][3]
        if old is not None:
            if ack is None: ack=json.loads(old)
            elif old!=canonical(ack): raise ValueError("shared birth outcome ack conflict")
            verify_ack(plan,outcome,ack,pins)
    ackpath=path/"birth-terminal-ack.json"
    if ackpath.exists() or ackpath.is_symlink():
        retained=settlement.private_read(ackpath)
        verify_ack(plan,outcome,retained,pins)
        if ack is not None and retained!=ack: raise ValueError("shared birth outcome retained ack conflict")
        ack=retained
    settlement.put_once(path,"birth-terminal-outcome.json",outcome)
    if ack is not None: settlement.put_once(path,ackpath.name,ack)
    store.db.execute("CREATE TABLE IF NOT EXISTS "+TABLE+"(request TEXT PRIMARY KEY,role TEXT NOT NULL,outcome BLOB NOT NULL,ack BLOB)")
    store.db.execute("INSERT OR REPLACE INTO "+TABLE+" VALUES(?,?,?,?)",
        (plan["request"],role,canonical(outcome),canonical(ack) if ack is not None else None))
    return {"outcome":outcome,"ack":ack,"settled":ack is not None,
            "remoteReference":outcome["body"]["child"] if role=="father" else None,
            "resumeAllowed":False,"ecologyWrites":False}


def export(master,request,key,pins,*,confirm,ack=None,expected_terminal=None):
    offline.require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            plan,role,path,_=parent.committed(store,scope,request,key,pins)
            if role!="mother": raise ValueError("shared birth outcome mother owner")
            value=local_terminal(store,plan,path,pins)
            proof=cap.signed(DOMAIN,value,key)
            if expected_terminal is not None and expected_terminal!=proof:
                raise ValueError("shared birth terminal exchange conflict")
            return record(store,path,plan,role,proof,ack,pins)
    return fence.with_stopped_active(master,run)


def accept(master,request,key,pins,outcome,*,confirm):
    offline.require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            plan,role,path,_=parent.committed(store,scope,request,key,pins)
            if role!="father": raise ValueError("shared birth outcome father owner")
            value=verify(plan,outcome,pins)
            local=settlement.private_read(path/"birth-parent-reference.json")
            f=parent.verify(plan,"father",local,pins)
            if f!=parent.projection(store.load()["data"],plan,"father"):
                raise ValueError("shared birth outcome stale father")
            if value["child"] is not None and value["child"]["generation"]<=f["generation"]:
                raise ValueError("shared birth outcome generation")
            ack=cap.signed(ACK,statement(plan,outcome),key)
            return record(store,path,plan,role,outcome,ack,pins)
    return fence.with_stopped_active(master,run)


def advance_and_export(master,request,key,pins,repo,godot_bin,*,max_steps=8,ticks=300,confirm,require_policy=None):
    """Drive a bounded maternal gestation batch and publish its terminal outcome.

    Restarting after a completed native checkpoint or an interrupted outcome
    publication reuses the existing signed evidence. A nonterminal batch
    never creates an outcome, clears quarantine, or authorizes a world resume.
    Paternal acknowledgement and active-store release remain separate.
    """
    offline.require_confirmation(confirm)
    receipt=progress.advance_batch(master,request,key,pins,repo,godot_bin,
        max_steps=max_steps,ticks=ticks,confirm=confirm,
        **({"require_policy":require_policy} if require_policy is not None else {}))
    if require_policy is not None: require_policy()
    state=receipt["body"]["state"]
    if state in ("born","lost"):
        terminal=export(master,request,key,pins,confirm=confirm)
        if terminal["outcome"]["body"]["progress"]!=receipt:
            raise ValueError("shared birth outcome batch checkpoint changed")
        return {"state":state,"progress":receipt,**terminal}
    if state not in ("gestating","mature"):
        raise ValueError("shared birth outcome batch state")
    return {"state":state,"progress":receipt,"outcome":None,"ack":None,
            "settled":False,"remoteReference":None,"resumeAllowed":False,
            "ecologyWrites":False}
