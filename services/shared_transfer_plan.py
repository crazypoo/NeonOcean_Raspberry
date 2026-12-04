"""Pure two-snapshot transfer planning, not an authoritative executor.

Never publish these snapshots through the guest projection protocol. The
caller's actual committed heads must be rechecked under both owners before
any future apply. No DB writes, ownership assignment, or automatic commit.
"""
import hashlib
import math
from copy import deepcopy
from . import shared_eligibility as eligibility, shared_transaction as tx, shared_contract as wire
from .world_migration import _transform_checked, validate_body_index
from .world_store import validate

POOLS=("digest","gut","body")

def mass(value):
    if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=1_000_000:
        raise ValueError("shared invalid mass")
    return float(value)

def close(a,b):
    return math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-8)

def totals(data):
    index=validate_body_index(data)
    if index is None: raise ValueError("shared structural ledger required")
    rows=data["world"]["creatures"]
    return {"digest":math.fsum(mass(c.get("digest_mass",0)) for c in rows),
            "gut":math.fsum(mass(c.get("gut_waste",0)) for c in rows),
            "body":math.fsum(mass(v) for v in index.values())}

def hash_snapshot(data):
    return hashlib.sha256(validate(data)).hexdigest()

def check(before,after,uid):
    a,b=before;x,y=after
    def ids(d):
        return {c["uuid"] for c in d["world"]["creatures"]}
    if ids(a)&ids(b) or uid not in ids(a) or uid in ids(b) or ids(x)!=ids(a)-{uid} or ids(y)!=ids(b)|{uid}:
        raise ValueError("shared transfer ownership")
    old=next(c for c in a["world"]["creatures"] if c["uuid"]==uid)
    new=next(c for c in y["world"]["creatures"] if c["uuid"]==uid)
    for key in ("uuid","spec","age_seconds","genome","health","digest_mass","gut_waste","structural_mass"):
        if old.get(key)!=new.get(key): raise ValueError("shared biological state changed")
    if x["life"]["lineage"][uid].get("removed_at") is None or y["life"]["lineage"][uid].get("removed_at") is not None:
        raise ValueError("shared lineage departure/arrival")
    moved={"digest":mass(old.get("digest_mass",0)),"gut":mass(old.get("gut_waste",0)),"body":mass(old["structural_mass"])}
    at,bt,xt,yt=map(totals,(a,b,x,y))
    for pool in POOLS:
        if not (close(at[pool]-xt[pool],moved[pool]) and close(yt[pool]-bt[pool],moved[pool]) and close(at[pool]+bt[pool],xt[pool]+yt[pool])):
            raise ValueError("shared mass conservation "+pool)
    for pre,post,direction in ((a,x,"Out"),(b,y,"In")):
        m,n=pre["balance"]["materialLedger"],post["balance"]["materialLedger"]
        for pool in ("digest","gut"):
            k=pool+direction
            if not close(mass(n[k])-mass(m[k]),moved[pool]): raise ValueError("shared material flux "+k)
        k="externalOutput" if direction=="Out" else "externalInput"
        if not close(mass(n[k])-mass(m[k]),moved["digest"]+moved["gut"]): raise ValueError("shared external flux")
        k="emigration" if direction=="Out" else "immigration"
        if not close(mass(post["balance"]["bodyShadow"][k])-mass(pre["balance"]["bodyShadow"].get(k,0)),moved["body"]):
            raise ValueError("shared body flux")
    return moved

def plan(source,target,uid,repo,*,source_owner,target_owner,source_epoch,target_epoch,request_id,now=None,returning=False,extended=False):
    if not all(wire.hex64(v) for v in (source_owner,target_owner,source_epoch,target_epoch,request_id)) or source_owner==target_owner:
        raise ValueError("shared transfer identity")
    decision=eligibility.preview(source,target,uid,repo,now,returning=returning,extended=extended)
    if not decision["candidate"]:
        return {"candidate":False,"reasons":decision["reasons"],"migrationAllowed":False,"ecologyWrites":False}
    a,b=source["data"],target["data"]
    x,y=deepcopy(a),deepcopy(b)
    c=next(c for c in x["world"]["creatures"] if c["uuid"]==uid)
    row=x["life"]["lineage"][uid]
    # Owner IDs namespace the migration history in this isolated dry run.
    x,y=_transform_checked(x,y,uid,source_owner,target_owner,c,row)
    # Like the established offline migration writer, do not reuse the
    # prior engine checkpoint as a migration delta.
    for data in (x,y): data.pop("commitJournal",None)
    moved=check((a,b),(x,y),uid)
    manifest={"version":1,"sourceBefore":hash_snapshot(a),"targetBefore":hash_snapshot(b),
              "sourceAfter":hash_snapshot(x),"targetAfter":hash_snapshot(y),"moved":moved,
              "beforeMass":{"source":totals(a),"target":totals(b)},
              "afterMass":{"source":totals(x),"target":totals(y)}}
    payload=hashlib.sha256(tx.canonical(manifest)).hexdigest()
    intent=tx.intent({"version":1,"kind":"migration_intent","id":request_id,
        "source":source_owner,"target":target_owner,"sourceEpoch":source_epoch,"targetEpoch":target_epoch,
        "sourceRevision":decision["sourceRevision"],"targetRevision":decision["targetRevision"],
        "subject":uid,"species":c["spec"]["id"],"payloadDigest":payload})
    return {"candidate":True,"intent":intent,"manifest":manifest,
            "sourceAfter":x,"targetAfter":y,"migrationAllowed":False,"ecologyWrites":False}
