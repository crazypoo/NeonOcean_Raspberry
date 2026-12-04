"""Renewable bilateral school memberships; no remote resident copies.

The receiver's signed offer binds its rank, the source attempt binds its
rank, and the source activates only on an exact committed hit receipt.
Renewals preserve the stable pair identity. A different partner requires
expiry or native local departure; this is not a transitive multi-peer pack.
"""
from copy import deepcopy
from . import shared_v2_capsule as cap
from . import shared_contract as wire

LEASE=60.0
RENEW=25.0

def rank(c):
    from .shared_contact import numeric
    bold=c.get("genome",{}).get("boldness")
    if not all(numeric(v,0,hi) for v,hi in ((c.get("health"),100),(c.get("energy"),100),(bold,1))):
        raise ValueError("shared group rank")
    return float(c["health"])+float(c["energy"])+float(bold)*10

def identity(b):
    members=sorted([[b["source"],b["sourceScope"],b["actor"]],[b["target"],b["targetScope"],b["victim"]]])
    return cap.hash_value({"domain":"shared-school-pair-v1","species":b["actorSpecies"],"members":members})

def permits(row,peer,owner,scope,now):
    pending=row.get("sharedGroupProposal")
    if isinstance(pending,dict) and pending.get("expiresAt",0)>now: return False
    old=row.get("sharedGroup")
    if not isinstance(old,dict) or old.get("expiresAt",0)<=now: return True
    return (old.get("peer"),old.get("peerOwner"),old.get("peerScope"))==(peer,owner,scope) and old["expiresAt"]-now<=RENEW

def compatible_actor(row,owner,scope,now):
    # Source scheduler can renew only with its already paired owner, and
    # should not poll for replacement while a live lease has time remaining.
    pending=row.get("sharedGroupProposal")
    if isinstance(pending,dict) and pending.get("expiresAt",0)>now: return False
    old=row.get("sharedGroup")
    return (not isinstance(old,dict) or old.get("expiresAt",0)<=now
            or (old.get("peerOwner"),old.get("peerScope"))==(owner,scope)
            and old["expiresAt"]-now<=RENEW)

def membership(b,d,source):
    a,t=d["sourceRank"],b["targetRank"]
    leader_source=a>t or (a==t and b["actor"]<b["victim"])
    return {"version":1,"group":identity(b),"request":b["id"],
            "peer":b["victim"] if source else b["actor"],
            "peerOwner":b["target"] if source else b["source"],
            "peerScope":b["targetScope"] if source else b["sourceScope"],
            "leader":b["actor"] if leader_source else b["victim"],
            "leaderOwner":b["source"] if leader_source else b["target"],
            "edge":"right" if (b["source"]<b["target"])==source else "left",
            "direction":b["schoolDirection"],"species":b["actorSpecies"],
            "expiresAt":d["at"]+LEASE}

def propose(after,row,b,now):
    row["sharedGroupProposal"]=membership(b,{"sourceRank":rank(row),"at":now},True)

def accept(after,row,b,d):
    row["sharedGroup"]=membership(b,d,False)
    row.pop("sharedGroupProposal",None)

def acknowledge(data,b,d,r):
    if b["purpose"]!="group": return data
    uid=b["actor"]
    row=next((c for c in data["world"]["creatures"] if c["uuid"]==uid),None)
    if row is None: return data
    candidate=membership(b,d,True)
    if row.get("sharedGroupProposal")!=candidate: return data
    after=deepcopy(data);after.pop("commitJournal",None)
    c=next(c for c in after["world"]["creatures"] if c["uuid"]==uid)
    c.pop("sharedGroupProposal",None)
    if r["outcome"]=="hit":
        c["sharedGroup"]=candidate
    after["world"].get("lifeSummaries",{}).pop(uid,None)
    return after

def validate_change(current,after,event):
    before={r["uuid"]:r for r in current["world"]["creatures"]}
    for row in after["world"]["creatures"]:
        old=before.get(row["uuid"],{})
        for field in ("sharedGroup","sharedGroupProposal"):
            value=row.get(field)
            if value is None or value==old.get(field): continue
            if not event or event.get("kind") not in ("contact_attempt","contact_result","contact_ack"):
                raise ValueError("shared group requires exact signed contact")
            b=event["attempt"]["body"]["offer"]["body"]
            if b.get("purpose")!="group" or row["uuid"] not in (b["actor"],b["victim"]) or value.get("request")!=b["id"]:
                raise ValueError("shared group signed identity")
