"""Bounded owner-local school graph of renewable bilateral memberships.

Each edge retains its original signed offer/attempt/result identity.
Only the local resident is changed; remote identities remain references.
Multiple direct neighbors are allowed, not a globally agreed roster or
transitive ecological authority. Legacy single-edge snapshots still load.
"""
from copy import deepcopy
from . import shared_v2_capsule as cap
from . import shared_contract as wire

LEASE=60.0
RENEW=25.0
MAX_NEIGHBORS=3

def rank(c):
    from .shared_contact import numeric
    bold=c.get("genome",{}).get("boldness")
    if not all(numeric(v,0,hi) for v,hi in ((c.get("health"),100),(c.get("energy"),100),(bold,1))):
        raise ValueError("shared group rank")
    return float(c["health"])+float(c["energy"])+float(bold)*10

def identity(b):
    members=sorted([[b["source"],b["sourceScope"],b["actor"]],[b["target"],b["targetScope"],b["victim"]]])
    return cap.hash_value({"domain":"shared-school-pair-v1","species":b["actorSpecies"],"members":members})

def live_links(row,now):
    links=row.get("sharedGroupLinks")
    if links is None:
        old=row.get("sharedGroup")
        return {old["peerOwner"]:old} if isinstance(old,dict) and old.get("expiresAt",0)>now else {}
    if not isinstance(links,dict) or len(links)>MAX_NEIGHBORS:
        raise ValueError("shared group neighbor budget")
    return {owner:edge for owner,edge in links.items() if edge["expiresAt"]>now}

def permits(row,peer,owner,scope,now):
    pending=row.get("sharedGroupProposal")
    if isinstance(pending,dict) and pending.get("expiresAt",0)>now: return False
    links=live_links(row,now);old=links.get(owner)
    if old is not None:
        return (old["peer"],old["peerScope"])==(peer,scope) and old["expiresAt"]-now<=RENEW
    # Legacy one-edge snapshots must renew their existing pair first.
    if links and "sharedGroupLinks" not in row: return False
    return len(links)<MAX_NEIGHBORS

def compatible_actor(row,owner,scope,now):
    pending=row.get("sharedGroupProposal")
    if isinstance(pending,dict) and pending.get("expiresAt",0)>now: return False
    links=live_links(row,now);old=links.get(owner)
    if old is not None:
        return (scope is None or old["peerScope"]==scope) and old["expiresAt"]-now<=RENEW
    return len(links)<MAX_NEIGHBORS and (not links or "sharedGroupLinks" in row)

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

def install(row,b,d,source,now):
    member=membership(b,d,source)
    owner=member["peerOwner"]
    # A legacy edge is superseded only by its signed renewal.
    links=live_links(row,now) if "sharedGroupLinks" in row else {}
    if owner not in links and len(links)>=MAX_NEIGHBORS:
        raise ValueError("shared group neighbor capacity")
    links[owner]={**member,"localRank":d["sourceRank"] if source else b["targetRank"],
                  "peerRank":b["targetRank"] if source else d["sourceRank"]}
    row["sharedGroupLinks"]=links
    # Retain the legacy pair projection for existing consumers.
    row["sharedGroup"]=member

def accept(after,row,b,d,now=None):
    install(row,b,d,False,d["at"] if now is None else now)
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
    if r["outcome"]=="hit" and r.get("at",d["at"])<candidate["expiresAt"]:
        install(c,b,d,True,r.get("at",d["at"]))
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

        links=row.get("sharedGroupLinks",{})
        if not isinstance(links,dict) or len(links)>MAX_NEIGHBORS:
            raise ValueError("shared group neighbor budget")
        seen=set()
        for owner,edge in links.items():
            if (not wire.hex64(owner) or not isinstance(edge,dict) or edge.get("peerOwner")!=owner
                    or not wire.hex64(edge.get("group")) or edge["group"] in seen):
                raise ValueError("shared group neighbor identity")
            seen.add(edge["group"])
            from .shared_contact import numeric
            if not numeric(edge.get("peerRank"),0,210) or not numeric(edge.get("localRank"),0,210):
                raise ValueError("shared group neighbor rank")
            if old.get("sharedGroupLinks",{}).get(owner)==edge: continue
            if not event or event.get("kind") not in ("contact_result","contact_ack"):
                raise ValueError("shared group neighbor requires signed acceptance")
            b=event["attempt"]["body"]["offer"]["body"]
            source=event["kind"]=="contact_ack"
            expected_subject=b["actor"] if source else b["victim"]
            expected_owner=b["target"] if source else b["source"]
            if (b.get("purpose")!="group" or row["uuid"]!=expected_subject
                    or owner!=expected_owner or edge.get("request")!=b["id"]):
                raise ValueError("shared group neighbor acceptance binding")
