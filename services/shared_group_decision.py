"""All-current-owner endorsement of a reciprocal school view.

Endorsements are durable, one per wall-clock window per device, and only
confirm an exact observed decision digest. They cannot grant a write,
migration, strike, resource credit or independent topology authority.
"""
from pathlib import Path
from . import shared_v2_capsule as cap, shared_contract as wire
from . import shared_contact as contact, shared_identity as keys
from . import shared_settlement as settlement, shared_term_journal as journal
from . import shared_transaction as tx

DOMAIN="shared-group-decision-v1"
WINDOW=60
NAME="ecology-group-last-endorsement-v1.json"

def candidate(view,round_value,now):
    if not view["complete"] or not view["consistent"] or not view["components"]: return None
    slot=int(now//WINDOW)
    expires=min((slot+1)*WINDOW,view["edgeExpiresAt"])
    if expires<=now: return None
    return {"version":1,"round":round_value,"slot":slot,"expiresAt":expires,
            "digest":cap.hash_value({"round":round_value,"components":view["components"],"edges":view["edgeDigest"]})}

def read_vote(proof,owner,pins,round_value,now=None):
    body=cap.verify(DOMAIN,proof,owner,pins)
    if not isinstance(body,dict) or set(body)!={"version","owner","decision"} or type(body["version"]) is not int or body["version"]!=1 or body["owner"]!=owner:
        raise ValueError("shared group endorsement owner")
    value=body["decision"]
    if (not isinstance(value,dict) or set(value)!={"version","round","slot","expiresAt","digest"}
            or type(value["version"]) is not int or value["version"]!=1
            or value["round"]!=round_value or owner not in round_value["members"]
            or type(value["slot"]) is not int or value["slot"]<0
            or not contact.numeric(value["expiresAt"],value["slot"]*WINDOW,(value["slot"]+1)*WINDOW)
            or not wire.hex64(value["digest"])):
        raise ValueError("shared group endorsement decision")
    if now is not None and (value["slot"]!=int(now//WINDOW) or now>=value["expiresAt"]):
        raise ValueError("shared group endorsement expired")
    return body

def issue(key,pins,value,now):
    if value is None: return None
    owner=wire.identity(keys.public_key(key))
    root=keys.private_dir(Path(key).parent)
    proof=cap.signed(DOMAIN,{"version":1,"owner":owner,"decision":value},key)
    read_vote(proof,owner,pins,value["round"],now)
    # Same lock as topology votes; never overwrite a conflicting retained
    # endorsement during the same window, even after process restart.
    from .shared_independent_release import atomic_private
    with journal.admission(root) as held:
        if not held: return None
        try: old=settlement.private_read(root/NAME)
        except FileNotFoundError: old=None
        if old is not None:
            prior=old["body"]["decision"]
            read_vote(old,owner,pins,prior["round"])
            if prior["slot"]>value["slot"]: return None
            if prior["slot"]==value["slot"]: return old if prior==value else None
        atomic_private(root/NAME,tx.canonical(proof))
        return proof

def matching_voters(value,votes):
    if value is None: return []
    return sorted(o for o,p in votes.items() if o in value["round"]["members"]
                  and p["body"]["owner"]==o and p["body"]["decision"]==value)

def verify_certificate(value,votes,pins,now):
    if value is None or set(votes)!=set(value["round"]["members"]):
        raise ValueError("shared group endorsement certificate incomplete")
    for owner,proof in votes.items():
        body=read_vote(proof,owner,pins,value["round"],now)
        if body["decision"]!=value: raise ValueError("shared group endorsement certificate mismatch")
    return {"decision":value,"votes":votes,"writes":False}
