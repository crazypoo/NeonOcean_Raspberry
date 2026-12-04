"""Typed resource escrow protocol for owner-local frame candidates.

Only a target-signed invitation and a committed donor debit can authorize
credit. Signatures are evidence, not a transport or a world writer.
The journal must publish a proof only after its snapshot commit.
"""
import math
import time
from . import shared_v2_capsule as cap, shared_contract as wire, shared_identity as keys
from . import shared_stock_plan as stock, shared_detritus_plan as organic, shared_boundary_flux as flux
from . import shared_runtime as runtime
from .shared_transfer_plan import hash_snapshot, close
from .shared_transaction import MAX_REV

DOMAIN="resource-v2-"
KINDS=("stock","organic","mineral")
OFFER_SECONDS=120
# Conservative experimental stock-only policy, not scientific equilibrium targets.
AUTO_LOW=25.0
AUTO_RESERVE=50.0
AUTO_BATCH=4.0
AUTO_MIN=1.0
AUTO_ORGANIC_COUNT=4
AUTO_ORGANIC_MASS=4.0
AUTO_MINERAL_STEP=1.0
AUTO_MINERAL_MIN=.001


def owner(key):
    return wire.identity(keys.public_key(key))


def payload(kind,rows,source_index):
    if type(source_index) is not int or source_index not in (0,1) or not isinstance(rows,list):
        raise ValueError("resource v2 payload direction")
    if kind=="stock":
        if not 1<=len(rows)<=stock.MAX_REQUESTS: raise ValueError("resource v2 stock budget")
        result=sorted((stock.request(r) for r in rows),key=lambda r:r["id"])
        if len({r["id"] for r in result})!=len(result): raise ValueError("resource v2 duplicate stock")
        mass=math.fsum(r["amount"] for r in result)
    elif kind=="organic":
        if not 1<=len(rows)<=16: raise ValueError("resource v2 particle budget")
        result=[]
        for r in rows:
            if not isinstance(r,dict) or set(r)!={"index","kind","amount","before","arrival"}:
                raise ValueError("resource v2 particle fields")
            expected=organic.particle(r["before"],r["index"],source_index)
            if r!=expected: raise ValueError("resource v2 particle binding")
            result.append(expected)
        result.sort(key=lambda r:r["index"])
        if len({r["index"] for r in result})!=len(result): raise ValueError("resource v2 duplicate particle")
        mass=math.fsum(r["amount"] for r in result)
    elif kind=="mineral":
        if not 1<=len(rows)<=8: raise ValueError("resource v2 mineral budget")
        result=[];seen=set()
        for r in rows:
            if not isinstance(r,dict) or set(r)!={"id","minDepth","maxDepth","amount"}:
                raise ValueError("resource v2 mineral fields")
            ident=r["id"]
            top=flux.number(r["minDepth"],0,12000);bottom=flux.number(r["maxDepth"],0,12000)
            amount=flux.number(r["amount"],0,100*flux.MAX_FRACTION)
            if not isinstance(ident,str) or not 1<=len(ident)<=64 or ident in seen or bottom<=top or (result and top!=result[-1]["maxDepth"]):
                raise ValueError("resource v2 band geometry")
            seen.add(ident);result.append({"id":ident,"minDepth":top,"maxDepth":bottom,"amount":amount})
        if math.fsum(r["amount"] for r in result)>100*flux.MAX_FRACTION+1e-10:
            raise ValueError("resource v2 mineral fraction")
        mass=math.fsum(r["amount"] for r in result)/stock.SCALE
    else: raise ValueError("resource v2 kind")
    if not math.isfinite(mass) or mass<=0: raise ValueError("resource v2 empty transfer")
    return result,mass


def automatic_organic_budget(rows,mass):
    # Native death can retain one whole carcass up to 25 mass units.
    # Never split a particle or increase the ordinary feces/detritus budget.
    return (len(rows)<=AUTO_ORGANIC_COUNT and mass<=AUTO_ORGANIC_MASS
            or len(rows)==1 and rows[0]["kind"]=="carcass" and mass<=25.0)


def read_offer(proof,pins):
    b=proof["body"]
    fields={"version","id","kind","source","target","sourceScope","targetScope","sourceIndex","rows","mass","descriptor","targetActivation","issuedAt","expiresAt"}
    if not isinstance(b,dict) or set(b) not in (fields,fields|{"autoStock"},fields|{"autoBoundary"}) or type(b["version"]) is not int or b["version"]!=2:
        raise ValueError("resource v2 offer fields")
    if not all(wire.hex64(b[k]) for k in ("id","source","target","sourceScope","targetScope")) or b["source"]==b["target"]:
        raise ValueError("resource v2 offer identity")
    rows,mass=payload(b["kind"],b["rows"],b["sourceIndex"])
    if "autoStock" in b and (b["autoStock"] is not True or b["kind"]!="stock" or mass>AUTO_BATCH
            or any(r["amount"]<AUTO_MIN for r in rows)):
        raise ValueError("resource automatic stock budget")
    if "autoBoundary" in b:
        if b["autoBoundary"] is not True or b["kind"] not in ("organic","mineral"):
            raise ValueError("resource automatic boundary policy")
        if b["kind"]=="organic" and not automatic_organic_budget(rows,mass):
            raise ValueError("resource automatic organic budget")
        if b["kind"]=="mineral" and (mass<AUTO_MINERAL_MIN or math.fsum(r["amount"] for r in rows)>100*min(flux.MAX_FRACTION,4.5*AUTO_MINERAL_STEP/flux.CELL_STEP)+1e-10):
            raise ValueError("resource automatic mineral budget")
    if rows!=b["rows"] or type(b["mass"]) not in (float,int) or mass!=b["mass"]:
        raise ValueError("resource v2 offer payload")
    from .shared_capture_meal import bind_offer
    bind_offer(b)
    from .shared_session import descriptor
    if descriptor(b["descriptor"])!=b["descriptor"] or b["descriptor"]["mode"]!="natural":
        raise ValueError("resource v2 descriptor")
    cap.validate_activation(b["targetActivation"])
    if any(type(b[k]) not in (int,float) or not math.isfinite(b[k]) or b[k]<0 for k in ("issuedAt","expiresAt")) or b["expiresAt"]!=b["issuedAt"]+OFFER_SECONDS:
        raise ValueError("resource v2 offer clock")
    return cap.verify(DOMAIN+"offer",proof,b["target"],pins)


def is_automatic(body):
    return body.get("autoStock") is True or body.get("autoBoundary") is True


def boundary_fraction(data,source_index):
    """Use the current actually captured by the active simulation.

    The native water column uses the same horizontal velocity and cell
    step. Retain the V2 one-reference-step wire budget (4.5 units/s)
    even for amplified scene/storm currents; this is not elapsed-time
    integration. Legacy or unavailable current evidence cannot export.
    """
    organic.require_boundary(data)
    if type(source_index) is not int or source_index not in (0,1):
        raise ValueError("resource automatic boundary direction")
    current=data["world"].get("current")
    if not isinstance(current,dict) or set(current)!={"$vec2"}:
        return 0.0
    velocity=current["$vec2"]
    if not isinstance(velocity,list) or len(velocity)!=2 or any(
            type(v) not in (int,float) or not math.isfinite(v) for v in velocity):
        return 0.0
    flow=float(velocity[0])
    if (source_index==0 and flow<=0) or (source_index==1 and flow>=0): return 0.0
    return min(flux.MAX_FRACTION,min(abs(flow),4.5)*AUTO_MINERAL_STEP/flux.CELL_STEP)


def check_auto_policy(data,b,direction):
    if b.get("autoBoundary"):
        organic.require_boundary(data)
        # Directed retained carcass transport is not water-current drift.
        # The exact bilateral origin is separately checked by read_offer and journal.
        if b["kind"]=="organic" and any("sharedMeal" in r["before"] for r in b["rows"]):
            if len(b["rows"])!=1: raise ValueError("capture meal exclusive transfer")
            return
        if direction=="debit":
            fraction=boundary_fraction(data,b["sourceIndex"])
            if fraction<=0: raise ValueError("resource automatic boundary current changed")
            if b["kind"]=="mineral":
                geometry,grid=flux.cells({"data":data})
                cell=flux.COLUMNS-1 if b["sourceIndex"]==0 else 0
                integrated=flux.shared_budget(data,b["sourceIndex"],geometry)
                if len(geometry)!=len(b["rows"]) or any(
                    (row["id"],row["minDepth"],row["maxDepth"])!=band or row["amount"]>values[cell]*fraction+1e-10
                    or (integrated is not None and row["amount"]>integrated[i]+1e-10)
                    for i,(row,band,values) in enumerate(zip(b["rows"],geometry,grid))):
                    raise ValueError("resource automatic mineral current budget")
        return
    if not b.get("autoStock"): return
    balances=data["balance"]["stocks"];amounts={}
    targets=None
    if direction=="admission":
        from .shared_feeding_plan import live_stock_targets
        targets=live_stock_targets(data,AUTO_LOW)
    for row in b["rows"]: amounts[row["stock"]]=amounts.get(row["stock"],0)+row["amount"]
    for kind,amount in amounts.items():
        if direction=="debit" and balances[kind]-amount<AUTO_RESERVE-1e-8:
            raise ValueError("resource automatic donor reserve")
        if direction=="admission" and balances[kind]+amount>targets[kind]+1e-8:
            raise ValueError("resource automatic target demand")


def candidate(data,b,direction):
    if direction=="debit": check_auto_policy(data,b,direction)
    if b["kind"]=="stock":
        result=stock.local_candidate(data,b["rows"],direction=direction)
    elif b["kind"]=="organic":
        result=organic.local_candidate(data,b["rows"],source_index=b["sourceIndex"],direction=direction,
            allow_reindex=b.get("autoBoundary") is True,allow_capture=True)
    elif b["kind"]=="mineral":
        result=flux.local_candidate(data,b["rows"],source_index=b["sourceIndex"],direction=direction)
        if direction=="debit" and b.get("autoBoundary") is True:
            flux.consume_shared_budget(data,result["data"],b["rows"],b["sourceIndex"])
    else: raise ValueError("resource v2 candidate kind")
    if not close(result["mass"],b["mass"]): raise ValueError("resource v2 candidate mass")
    return result["data"]


def offer(snapshot,repo,key,pins,*,source,source_scope,target_scope,activation,id,kind,rows,source_index,now=None,auto_stock=False,auto_boundary=False):
    if type(auto_stock) is not bool or type(auto_boundary) is not bool or (auto_stock and auto_boundary): raise ValueError("resource automatic policy")
    stamp=time.time() if now is None else now
    _,desc=runtime.project(snapshot,repo,stamp)
    normalized,mass=payload(kind,rows,source_index)
    b={"version":2,"id":id,"kind":kind,"source":source,"target":owner(key),
       "sourceScope":source_scope,"targetScope":target_scope,"targetActivation":activation,
       "sourceIndex":source_index,"rows":normalized,"mass":mass,"descriptor":desc,
       "issuedAt":stamp,"expiresAt":stamp+OFFER_SECONDS}
    if auto_stock: b["autoStock"]=True
    if auto_boundary: b["autoBoundary"]=True
    result=cap.signed(DOMAIN+"offer",b,key)
    read_offer(result,pins)
    check_auto_policy(snapshot["data"],b,"admission")
    candidate(snapshot["data"],b,"credit")
    return result


def current(snapshot,repo,b,now):
    sid,desc=runtime.project(snapshot,repo,now)
    if desc!=b["descriptor"]: raise ValueError("resource v2 incompatible current descriptor")
    return sid


def transition(snapshot,after):
    return {"head":snapshot["snapshotId"],"before":hash_snapshot(snapshot["data"]),"after":hash_snapshot(after)}


def check_transition(value):
    if (not isinstance(value,dict) or set(value)!={"head","before","after"}
            or type(value["head"]) is not int or not 1<=value["head"]<=MAX_REV
            or not all(wire.hex64(value[k]) for k in ("before","after")) or value["before"]==value["after"]):
        raise ValueError("resource v2 transition")
    return value


def debit(snapshot,repo,key,pins,offered,scope,*,now=None):
    stamp=time.time() if now is None else now
    b=read_offer(offered,pins)
    if owner(key)!=b["source"] or scope!=b["sourceScope"] or not b["issuedAt"]-cap.CLOCK_SKEW<=stamp<b["expiresAt"]:
        raise ValueError("resource v2 debit admission")
    from .shared_capture_meal import bind_offer
    tag=bind_offer(b)
    if tag is not None and stamp>=tag["expiresAt"]: raise ValueError("capture meal expired before debit")
    current(snapshot,repo,b,stamp)
    after=candidate(snapshot["data"],b,"debit")
    proof=cap.signed(DOMAIN+"debit",{"version":2,"offer":offered,"transition":transition(snapshot,after)},key)
    read_debit(proof,pins)
    return after,proof


def read_debit(proof,pins):
    p=proof["body"]
    if not isinstance(p,dict) or set(p)!={"version","offer","transition"} or type(p["version"]) is not int or p["version"]!=2:
        raise ValueError("resource v2 debit fields")
    b=read_offer(p["offer"],pins)
    check_transition(p["transition"])
    cap.verify(DOMAIN+"debit",proof,b["source"],pins)
    return p,b


def credit(snapshot,repo,key,pins,debited,scope,*,activation,now=None):
    stamp=time.time() if now is None else now
    _,b=read_debit(debited,pins)
    activation=cap.validate_activation(activation)
    old=b["targetActivation"]
    # A committed in-transit debit survives pause/resume and a later
    # activation of the same world. It never authorizes a different world.
    if (owner(key)!=b["target"] or scope!=b["targetScope"] or activation["worldId"]!=old["worldId"]
            or activation["worldEpoch"]<old["worldEpoch"] or activation["controlRevision"]<old["controlRevision"]):
        raise ValueError("resource v2 credit admission")
    current(snapshot,repo,b,stamp)
    after=candidate(snapshot["data"],b,"credit")
    receipt=cap.signed(DOMAIN+"credit",{"version":2,"id":b["id"],"debitDigest":cap.hash_value(debited),
        "transition":transition(snapshot,after)},key)
    read_credit(debited,receipt,pins)
    return after,receipt


def read_credit(debited,receipt,pins):
    _,b=read_debit(debited,pins)
    p=cap.verify(DOMAIN+"credit",receipt,b["target"],pins)
    if (not isinstance(p,dict) or set(p)!={"version","id","debitDigest","transition"}
            or type(p["version"]) is not int or p["version"]!=2 or p["id"]!=b["id"]
            or p["debitDigest"]!=cap.hash_value(debited)):
        raise ValueError("resource v2 credit binding")
    check_transition(p["transition"])
    return p


def admission(offered,key,pins,activation,nonce,*,now=None):
    """Target-local response to a fresh authenticated admission challenge."""
    b=read_offer(offered,pins)
    stamp=time.time() if now is None else now
    if (owner(key)!=b["target"] or activation!=b["targetActivation"] or not wire.hex64(nonce)
            or not b["issuedAt"]-cap.CLOCK_SKEW<=stamp<b["expiresAt"]):
        raise ValueError("resource v2 admission unavailable")
    return cap.signed(DOMAIN+"admission",{"version":2,"id":b["id"],"offerDigest":cap.hash_value(offered),
        "nonce":nonce,"activation":activation},key)


def verify_admission(proof,offered,pins,nonce=None):
    b=read_offer(offered,pins)
    p=cap.verify(DOMAIN+"admission",proof,b["target"],pins)
    if (not isinstance(p,dict) or set(p)!={"version","id","offerDigest","nonce","activation"}
            or type(p["version"]) is not int or p["version"]!=2 or p["id"]!=b["id"]
            or p["offerDigest"]!=cap.hash_value(offered) or p["activation"]!=b["targetActivation"]
            or not wire.hex64(p["nonce"]) or (nonce is not None and p["nonce"]!=nonce)):
        raise ValueError("resource v2 admission proof binding")
    return p

# Terminal proofs are domain-separated and bound to exact invitation/debit.
REFUSAL_GRACE=120

def cancel(offered,key,pins,scope,now):
    b=read_offer(offered,pins)
    if owner(key)!=b["source"] or scope!=b["sourceScope"] or now<b["expiresAt"]:
        raise ValueError("resource cancellation admission")
    return cap.signed(DOMAIN+"cancel",{"id":b["id"],"offerDigest":cap.hash_value(offered)},key)

def read_cancel(offered,proof,pins):
    b=read_offer(offered,pins)
    if cap.verify(DOMAIN+"cancel",proof,b["source"],pins)!={"id":b["id"],"offerDigest":cap.hash_value(offered)}:
        raise ValueError("resource cancellation binding")
    return b

def refuse(debited,key,pins,scope,now):
    _,b=read_debit(debited,pins)
    if owner(key)!=b["target"] or scope!=b["targetScope"] or now<b["expiresAt"]+REFUSAL_GRACE:
        raise ValueError("resource refusal admission")
    return cap.signed(DOMAIN+"refuse",{"id":b["id"],"debitDigest":cap.hash_value(debited)},key)

def read_refusal(debited,proof,pins):
    _,b=read_debit(debited,pins)
    if cap.verify(DOMAIN+"refuse",proof,b["target"],pins)!={"id":b["id"],"debitDigest":cap.hash_value(debited)}:
        raise ValueError("resource refusal binding")
    return b

def refund(snapshot,repo,key,pins,debited,refusal,scope,now):
    b=read_refusal(debited,refusal,pins)
    if owner(key)!=b["source"] or scope!=b["sourceScope"]:
        raise ValueError("resource refund scope")
    current(snapshot,repo,b,now)
    after=candidate(snapshot["data"],b,"refund")
    proof=cap.signed(DOMAIN+"refund",{"id":b["id"],"refusalDigest":cap.hash_value(refusal),
        "transition":transition(snapshot,after)},key)
    return after,{"refusal":refusal,"refund":proof}

def read_refund(debited,receipt,pins):
    if not isinstance(receipt,dict) or set(receipt)!={"refusal","refund"}:
        raise ValueError("resource refund fields")
    b=read_refusal(debited,receipt["refusal"],pins)
    p=cap.verify(DOMAIN+"refund",receipt["refund"],b["source"],pins)
    if set(p)!={"id","refusalDigest","transition"} or p["id"]!=b["id"] or p["refusalDigest"]!=cap.hash_value(receipt["refusal"]):
        raise ValueError("resource refund binding")
    return check_transition(p["transition"])
