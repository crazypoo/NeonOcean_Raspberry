"""Bounded independently verifiable historical-owner return evidence.

A route consists solely of already accepted, individually signed V2
capsules and their exact receiver receipts. All keys are self-certifying;
the two present peers must also match the transport's approved pins.
No nested route or inferred intermediate transfer is accepted.
"""
import json
from . import shared_v2_capsule as cap, shared_contract as wire
from . import shared_settlement as settlement, shared_transaction as tx

MAX_HOPS=4
MAX_TRAIL_BYTES=96*1024


def reference(offer):
    return offer.get("returnOf") or (offer.get("retryOf") or {}).get("returnOf")


def historical(offer):
    ref=reference(offer)
    return isinstance(ref,dict) and "trail" in ref


def shape(ref):
    if not isinstance(ref,dict) or set(ref)!={"id","capsuleDigest","generation","trail"}:
        raise ValueError("v2 historical return reference")
    trail=ref["trail"]
    if (not isinstance(trail,dict) or set(trail)!={"version","pins","legs"} or type(trail["version"]) is not int
            or trail["version"]!=1 or not isinstance(trail["pins"],dict)
            or not 2<=len(trail["pins"])<=MAX_HOPS+1 or not isinstance(trail["legs"],list)
            or not 2<=len(trail["legs"])<=MAX_HOPS or len(tx.canonical(trail))>MAX_TRAIL_BYTES):
        raise ValueError("v2 historical return proof budget")
    return trail


def original_destination(offer):
    if not historical(offer): return offer["source"]
    return shape(reference(offer))["legs"][0]["capsule"]["body"]["offer"]["body"]["target"]


def matches_export(capsule,ref):
    if "trail" not in ref: return cap.next_reference(capsule)==ref
    return ref["id"]==capsule["body"]["offer"]["body"]["id"] and ref["capsuleDigest"]==cap.hash_value(capsule)


def trust_view(pair,env=None):
    """New historical offers require the full explicit local trust policy.
    Transport stays bilateral; intermediary keys are not network routes.
    Without a managed policy, only explicitly supplied keys are allowed."""
    import os
    from pathlib import Path
    from . import shared_tls as tls
    from .shared_auto import read_policy
    env=os.environ if env is None else env
    path=env.get("NEONOCEAN_SHARED_POLICY")
    if not path:
        if env.get("NEONOCEAN_RELEASE_ROOT"): raise ValueError("historical return policy unavailable")
        return dict(pair),None
    policy,_,network=read_policy(Path(path))
    if not policy["enabled"]: raise ValueError("historical return policy disabled")
    approved={k:bytes.fromhex(v) for k,v in tls.Trust(policy["certificates"]).pins.items()}
    # The local owner is not in its own peer certificate roster. The
    # bilateral caller already authenticated and authorized the other peer.
    approved.update(pair)
    return approved,(policy,str(network))


def require_current_trust(offer,approved):
    if not historical(offer): return
    if not isinstance(approved,dict): raise ValueError("historical return explicit trust required")
    witness=shape(reference(offer))
    if any(approved.get(owner)!=bytes.fromhex(pub) for owner,pub in witness["pins"].items()):
        raise ValueError("historical return intermediary not approved")
    verify(offer,approved)


def verify(offer,approved=None):
    ref=reference(offer);trail=shape(ref)
    pins={}
    for owner,encoded in trail["pins"].items():
        if not wire.hex64(owner) or not wire.hex64(encoded): raise ValueError("v2 historical return public key")
        pub=bytes.fromhex(encoded)
        if wire.identity(pub)!=owner: raise ValueError("v2 historical return key identity")
        pins[owner]=pub
    if approved is not None:
        for owner in (offer["source"],offer["target"]):
            if approved.get(owner)!=pins.get(owner) or owner not in pins:
                raise ValueError("v2 historical return current pin")
    previous=None;last=None;used=set();owners=set()
    for leg in trail["legs"]:
        if not isinstance(leg,dict) or set(leg)!={"capsule","receipt"}:
            raise ValueError("v2 historical return leg")
        capsule=leg["capsule"];receipt=leg["receipt"]
        # Disallow recursion and skipped/refunded generations in witnesses.
        raw=capsule["body"]["offer"]["body"]
        if historical(raw) or "retryOf" in raw:
            raise ValueError("v2 historical return nested or retry leg")
        body,o=cap.read_capsule(capsule,pins)
        if o["subject"]!=offer["subject"] or o["id"] in used:
            raise ValueError("v2 historical return subject or duplicate")
        if cap.verify("imported",receipt,o["target"],pins)!={"version":2,"id":o["id"],
                "capsuleDigest":cap.hash_value(capsule),"targetScope":o["targetScope"]}:
            raise ValueError("v2 historical return arrival receipt")
        used.add(o["id"]);owners.update((o["source"],o["target"]))
        if previous is None:
            if (not matches_export(capsule,ref) or o["source"]!=offer["target"]
                    or body["sourceScope"]!=offer["targetScope"]):
                raise ValueError("v2 historical return opening export")
        else:
            pc,pr,pb,po=previous
            if (o["source"]!=po["target"] or body["sourceScope"]!=po["targetScope"]
                    or cap.generation(o)!=cap.generation(po)+1):
                raise ValueError("v2 historical return discontinuity")
            if o["target"]==po["source"]:
                if o.get("returnOf")!=cap.next_reference(pc) or o["targetScope"]!=pb["sourceScope"]:
                    raise ValueError("v2 historical return reversed leg")
            else:
                expected={"id":po["id"],"capsuleDigest":cap.hash_value(pc),
                          "generation":cap.generation(po)+1,"previousSource":po["source"],
                          "sourceScope":po["targetScope"],"receiptDigest":cap.hash_value(pr)}
                if o.get("forwardOf")!=expected:
                    raise ValueError("v2 historical return forward leg")
        previous=(capsule,receipt,body,o);last=previous
    if set(pins)!=owners or last[3]["target"]!=offer["source"] or ref["generation"]!=cap.generation(last[3])+1:
        raise ValueError("v2 historical return final holder")
    if "retryOf" in offer and offer["retryOf"]["sourceScope"]!=last[3]["targetScope"]:
        raise ValueError("v2 historical return retry source")
    return trail["legs"][0],trail["legs"][-1],last[3]["targetScope"]


def candidates(store,auth,remote,pins):
    """Use only locally retained contiguous witnesses. Missing evidence is
    not permission to return. Limit publication to one bounded route."""
    from . import shared_v2_store as v2
    if remote not in pins or pins.get(auth["owner"])!=bytes.fromhex(auth["public"]):
        return {}
    for c in sorted(store.load()["data"]["world"]["creatures"],key=lambda row:row["uuid"]):
        uid=c["uuid"]
        rows=sorted((json.loads(raw) for raw in v2.resident_subject_payloads(store.db,uid)),key=v2.event_generation)
        if not rows or rows[-1]["kind"]!="import": continue
        for index in range(len(rows)-2,max(-1,len(rows)-MAX_HOPS-1),-1):
            opening=rows[index]
            prior=opening["capsule"]["body"]["offer"]["body"]
            if opening["kind"]!="import" or prior["source"]!=remote: continue
            subset=rows[index:]
            if len(subset)>MAX_HOPS or any(r["kind"] not in ("import","export") for r in subset): continue
            legs=[];owners=set()
            try:
                for row in subset:
                    capsule=row["capsule"];o=capsule["body"]["offer"]["body"]
                    owners.update((o["source"],o["target"]))
                    receipt=row["receipt"] if row["kind"]=="import" else settlement.private_read(
                        v2.directory(store.root)/("v2-delivery-"+o["id"]+".json"))
                    legs.append({"capsule":capsule,"receipt":receipt})
                if not owners<=set(pins): continue
                ref={"id":prior["id"],"capsuleDigest":cap.hash_value(opening["capsule"]),
                     "generation":v2.event_generation(rows[-1])+1,
                     "trail":{"version":1,"pins":{p:pins[p].hex() for p in sorted(owners)},"legs":legs}}
                offer={"id":"", "source":auth["owner"],"target":remote,"subject":uid,
                       "targetScope":opening["capsule"]["body"]["sourceScope"],"returnOf":ref}
                cap.generation(offer)
                first,last,scope=verify(offer,pins)
                if scope!=auth["scope"] or last["capsule"]!=rows[-1]["capsule"] or last["receipt"]!=rows[-1]["receipt"]:
                    continue
                return {uid:ref}
            except (OSError,ValueError,KeyError,TypeError,AttributeError):
                continue
    return {}
