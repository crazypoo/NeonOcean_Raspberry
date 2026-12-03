"""Resource events in the existing V2 atomic snapshot/checkpoint journal.

Only WorldStore's fenced writer may append events. A signed candidate is
not a committed debit. Transport must read the committed journal instead.
No unilateral refund, timeout credit, or deletion of replay history.
"""
import json
from . import shared_resource_v2 as resource, shared_v2_capsule as cap
from . import shared_contract as wire, shared_identity as keys
from . import shared_transaction as tx
from .shared_transfer_plan import hash_snapshot

KINDS=("resource_debit","resource_credit","resource_settle")


def event_id(kind,request):
    return cap.hash_value({"domain":"resource-v2-journal","kind":kind,"request":request})


def make(kind,debited,pins,receipt=None):
    _,b=resource.read_debit(debited,pins)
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
    proof,b=resource.read_debit(value["debit"],pins)
    if set(pins)!={b["source"],b["target"]} or value["id"]!=event_id(value["kind"],b["id"]) or value["subject"]!="resource:"+value["id"]:
        raise ValueError("resource journal identity")
    if value["kind"]=="resource_debit":
        if value["receipt"] is not None: raise ValueError("resource journal debit receipt")
        transition=proof["transition"]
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
    side="target" if value["kind"]=="resource_credit" else "source"
    if (auth["owner"]!=b[side] or auth["scope"]!=b[side+"Scope"]
            or auth["public"]!=pins[auth["owner"]].hex()):
        raise ValueError("resource journal local scope")


def verify_history(records,auth):
    """Audit persisted local role and settle-to-debit linkage on every load."""
    groups={}
    for value in records:
        b,_,pins=verify(value)
        bind_owner(value,b,pins,auth)
        groups.setdefault(b["id"],{})[value["kind"]]=value
    for group in groups.values():
        debit=group.get("resource_debit");credit=group.get("resource_credit");settled=group.get("resource_settle")
        if credit is not None and (debit is not None or settled is not None):
            raise ValueError("resource journal mixed role")
        if settled is not None and (debit is None or settled["debit"]!=debit["debit"] or settled["pins"]!=debit["pins"]):
            raise ValueError("resource journal settlement without debit")


def existing(db,kind,request):
    from . import shared_v2_store as v2
    row=db.execute("SELECT payload,digest FROM "+v2.TABLE+" WHERE id=?",(event_id(kind,request),)).fetchone()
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
    if kind=="resource_settle":
        prior=existing(db,"resource_debit",b["id"])
        if prior is None or prior["debit"]!=value["debit"] or prior["pins"]!=value["pins"] or current!=data:
            raise ValueError("resource journal settlement must preserve ecology")
        return
    opposite="resource_credit" if kind=="resource_debit" else "resource_debit"
    if existing(db,opposite,b["id"]) is not None:
        raise ValueError("resource journal role conflict")
    from . import shared_v2_store as v2
    if transition["head"]!=v2.head(db)[0] or transition["before"]!=hash_snapshot(current) or transition["after"]!=hash_snapshot(data):
        raise ValueError("resource journal exact head binding")
    expected=resource.candidate(current,b,"debit" if kind=="resource_debit" else "credit")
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
