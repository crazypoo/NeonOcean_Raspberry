"""Resource events in the existing V2 atomic snapshot/checkpoint journal.

Only WorldStore's fenced writer may append events. A signed candidate is
not a committed debit. Transport must read the committed journal instead.
No unilateral refund, timeout credit, or deletion of replay history.
"""
import json
from typing import NamedTuple
from . import shared_resource_v2 as resource, shared_v2_capsule as cap
from . import shared_contract as wire, shared_identity as keys
from . import shared_transaction as tx
from .shared_transfer_plan import hash_snapshot

KINDS=("resource_debit","resource_credit","resource_settle","resource_cancel","resource_refuse","resource_refund")


def event_id(kind,request):
    return cap.hash_value({"domain":"resource-v2-journal","kind":kind,"request":request})


def make(kind,debited,pins,receipt=None):
    b=resource.read_offer(debited,pins) if kind=="resource_cancel" else resource.read_debit(debited,pins)[1]
    value={"id":event_id(kind,b["id"]),"kind":kind,"subject":"resource:"+event_id(kind,b["id"]),
           "debit":debited,"receipt":receipt,
           "pins":{uid:pins[uid].hex() for uid in (b["source"],b["target"])}}
    verify(value)
    return value


def verify(value):
    if (not isinstance(value,dict) or set(value)!={"id","kind","subject","debit","receipt","pins"}
            or value["kind"] not in KINDS or not isinstance(value["pins"],dict) or len(value["pins"])!=2):
        raise ValueError("resource journal fields")
    pins={}
    for uid,encoded in value["pins"].items():
        if not wire.hex64(uid) or not isinstance(encoded,str):
            raise ValueError("resource journal pin")
        pub=bytes.fromhex(encoded)
        if wire.identity(pub)!=uid: raise ValueError("resource journal pin identity")
        pins[uid]=pub
    kind=value["kind"]
    if kind=="resource_cancel":
        b=resource.read_cancel(value["debit"],value["receipt"],pins);proof=None
    else: proof,b=resource.read_debit(value["debit"],pins)
    if set(pins)!={b["source"],b["target"]} or value["id"]!=event_id(value["kind"],b["id"]) or value["subject"]!="resource:"+value["id"]:
        raise ValueError("resource journal identity")
    if value["kind"]=="resource_debit":
        if value["receipt"] is not None: raise ValueError("resource journal debit receipt")
        transition=proof["transition"]
    elif kind=="resource_cancel": transition=None
    elif kind=="resource_refuse":
        resource.read_refusal(value["debit"],value["receipt"],pins);transition=None
    elif kind=="resource_refund": transition=resource.read_refund(value["debit"],value["receipt"],pins)
    else:
        receipt=resource.read_credit(value["debit"],value["receipt"],pins)
        transition=receipt["transition"] if value["kind"]=="resource_credit" else None
    return b,transition,pins


def enrollment(db):
    row=db.execute("SELECT value FROM metadata WHERE key='shared_resident_escrow_v2'").fetchone()
    if not row: raise ValueError("resource journal enrollment required")
    body=json.loads(row[0])["body"]
    return body


def bind_owner(value,b,pins,auth):
    side="target" if value["kind"] in ("resource_credit","resource_refuse") else "source"
    if (auth["owner"]!=b[side] or auth["scope"]!=b[side+"Scope"]
            or auth["public"]!=pins[auth["owner"]].hex()):
        raise ValueError("resource journal local scope")


class SettlementReceipt(NamedTuple):
    """Identity of a signed, retained resource journal leg.

    These are projections of the authoritative journal payload, not a
    separate ledger, receipt file, or permission to mint material.
    """
    share_id:str
    transaction_id:str
    kind:str
    event_id:str
    event_digest:str
    mass:float


def capture_receipt(value,verified_body):
    from .shared_capture_meal import bind_offer, share_identity
    tag=bind_offer(verified_body)
    if tag is None: return None
    mass=verified_body["mass"]
    return SettlementReceipt(share_identity(tag),verified_body["id"],value["kind"],
                             value["id"],cap.hash_value(value),mass)


def add_history(groups,value,auth,meal_groups=None):
    """Keep only compact, verified evidence digests for each transaction.

    Full signature validation happens before projection. A terminal row
    must bind the same signed debit and peer pins as its original debit.
    """
    body,_,pins=verify(value)
    bind_owner(value,body,pins,auth)
    group=groups.setdefault(body["id"],{})
    kind=value["kind"]
    if kind in group: raise ValueError("resource journal duplicate history role")
    group[kind]=(cap.hash_value(value["debit"]),cap.hash_value(value["pins"]))
    if meal_groups is not None:
        from .shared_capture_meal import project_history
        project_history(meal_groups,body,kind,capture_receipt(value,body))


def verify_groups(groups):
    for group in groups.values():
        debit=group.get("resource_debit");credit=group.get("resource_credit");settled=group.get("resource_settle")
        cancelled=group.get("resource_cancel");refused=group.get("resource_refuse");refund=group.get("resource_refund")
        if cancelled is not None and len(group)!=1: raise ValueError("resource journal cancelled conflict")
        if (credit is not None or refused is not None) and len(group)!=1:
            raise ValueError("resource journal mixed role")
        if settled is not None and refund is not None: raise ValueError("resource journal terminal conflict")
        for terminal in (settled,refund):
            if terminal is not None and (debit is None or terminal!=debit):
                raise ValueError("resource journal terminal without debit")


def verify_history(records,auth):
    from .shared_capture_meal import verify_history as verify_meal_history
    groups={};meal_groups={}
    for value in records: add_history(groups,value,auth,meal_groups)
    verify_groups(groups)
    verify_meal_history(meal_groups)


def existing(db,kind,request):
    from . import shared_v2_store as v2
    from . import shared_resource_archive as archive
    row=archive.lookup(db,v2.TABLE,event_id(kind,request))
    if row is None: return None
    value=json.loads(row[0])
    if v2.sha(row[0])!=row[1] or tx.canonical(value)!=row[0] or value["kind"]!=kind:
        raise ValueError("resource journal stored event integrity")
    verify(value)
    return value


def validate_event(db,current,data,value):
    b,transition,pins=verify(value)
    bind_owner(value,b,pins,enrollment(db))
    kind=value["kind"]
    if existing(db,kind,b["id"]) is not None:
        raise ValueError("resource journal duplicate event")
    conflicts={
        "resource_cancel":("resource_debit","resource_settle","resource_refund","resource_credit","resource_refuse"),
        "resource_debit":("resource_cancel","resource_credit","resource_refuse","resource_settle","resource_refund"),
        "resource_credit":("resource_refuse","resource_debit","resource_cancel","resource_settle","resource_refund"),
        "resource_refuse":("resource_credit","resource_debit","resource_cancel","resource_settle","resource_refund"),
        "resource_settle":("resource_refund","resource_cancel","resource_credit","resource_refuse"),
        "resource_refund":("resource_settle","resource_cancel","resource_credit","resource_refuse"),
    }
    if any(existing(db,k,b["id"]) is not None for k in conflicts[kind]):
        raise ValueError("resource journal terminal or role conflict")
    if kind in ("resource_settle","resource_refund"):
        prior=existing(db,"resource_debit",b["id"])
        if prior is None or prior["debit"]!=value["debit"] or prior["pins"]!=value["pins"]:
            raise ValueError("resource journal terminal requires exact debit")
    # Every signed terminal leg participates in the same capture-share
    # history, including refunds, refusals and cancels before early return.
    from .shared_capture_meal import bind_offer, check_history
    if bind_offer(b) is not None:
        check_history(db,b,kind,enrollment(db),capture_receipt(value,b))
    if kind in ("resource_cancel","resource_refuse","resource_settle"):
        if current!=data: raise ValueError("resource journal terminal must preserve ecology")
        return
    from . import shared_v2_store as v2
    if transition["head"]!=v2.head(db)[0] or transition["before"]!=hash_snapshot(current) or transition["after"]!=hash_snapshot(data):
        raise ValueError("resource journal exact head binding")
    from .shared_capture_meal import check_journal
    check_journal(db,current,b,kind,pins,history_checked=True)
    expected=resource.candidate(current,b,{"resource_debit":"debit","resource_credit":"credit","resource_refund":"refund"}[kind])
    if expected!=data:
        raise ValueError("resource journal unrelated ecology change")


def prepare(store,request,key,pins,repo,enrollment_body,now,activation):
    """Compute an idempotent event and detached candidate for a local frame.

    Callers must check admission policy/lease before committing the debit.
    A target that cannot accept a committed debit retains it in transit.
    """
    if enrollment_body["public"]!=keys.public_key(key).hex():
        raise ValueError("resource journal frame owner")
    if not isinstance(request,dict): raise ValueError("resource journal request")
    kind=request.get("kind")
    current=store.load();scope=enrollment_body["scope"]
    if kind in ("resource_cancel","resource_refuse","resource_refund"):
        expected={"kind","offer"} if kind=="resource_cancel" else ({"kind","debit","refusal"} if kind=="resource_refund" else {"kind","debit"})
        if set(request)!=expected: raise ValueError("resource terminal request fields")
        evidence=request["offer"] if kind=="resource_cancel" else request["debit"]
        b=resource.read_offer(evidence,pins) if kind=="resource_cancel" else resource.read_debit(evidence,pins)[1]
        old=existing(store.db,kind,b["id"])
        if old is not None:
            bind_owner(old,b,pins,enrollment_body)
            if old["debit"]!=evidence or (kind=="resource_refund" and old["receipt"]["refusal"]!=request["refusal"]):
                raise ValueError("resource terminal replay conflict")
            return None,old
        after=current["data"]
        if kind=="resource_cancel": receipt=resource.cancel(evidence,key,pins,scope,now)
        elif kind=="resource_refuse":
            receipt=resource.refuse(evidence,key,pins,scope,now)
        else: after,receipt=resource.refund(current,repo,key,pins,evidence,request["refusal"],scope,now)
        event=make(kind,evidence,pins,receipt)
        validate_event(store.db,current["data"],after,event)
        return after,event
    if kind=="resource_debit" and set(request)=={"kind","offer"}:
        b=resource.read_offer(request["offer"],pins)
        if enrollment_body["owner"]!=b["source"] or scope!=b["sourceScope"]:
            raise ValueError("resource journal debit scope")
        old=existing(store.db,kind,b["id"])
        if old is not None:
            if old["debit"]["body"]["offer"]!=request["offer"]:
                raise ValueError("resource journal debit replay conflict")
            return None,old
        after,proof=resource.debit(current,repo,key,pins,request["offer"],scope,now=now)
        return after,make(kind,proof,pins)
    if kind=="resource_credit" and set(request)=={"kind","debit"}:
        _,b=resource.read_debit(request["debit"],pins)
        if enrollment_body["owner"]!=b["target"] or scope!=b["targetScope"]:
            raise ValueError("resource journal credit scope")
        old=existing(store.db,kind,b["id"])
        if old is not None:
            if old["debit"]!=request["debit"]: raise ValueError("resource journal credit replay conflict")
            return None,old
        after,receipt=resource.credit(current,repo,key,pins,request["debit"],scope,activation=activation,now=now)
        return after,make(kind,request["debit"],pins,receipt)
    if kind=="resource_settle" and set(request)=={"kind","debit","receipt"}:
        value=make(kind,request["debit"],pins,request["receipt"])
        b,_,verified=verify(value)
        bind_owner(value,b,verified,enrollment_body)
        old=existing(store.db,kind,b["id"])
        if old is not None:
            if old!=value: raise ValueError("resource journal settlement replay conflict")
            return None,old
        validate_event(store.db,current["data"],current["data"],value)
        return current["data"],value
    raise ValueError("resource journal request kind")
