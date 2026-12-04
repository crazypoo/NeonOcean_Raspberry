"""Organic particle transport candidates; no decomposition or commit authority.

Source export is distinct from scavenging, mineralization and overflow.
Local debit and credit can be recomputed separately; a durable transaction
journal is still required before any candidate becomes authoritative.
"""
import math
from copy import deepcopy
from . import shared_runtime as runtime, shared_stock_plan as stock
from .shared_ledger_gate import require_inventory
from .shared_transfer_plan import close, hash_snapshot
from .world_store import validate

# Native death produces bounded carcass particles in the same organic pool.
# Preserve the original kind on arrival/refund; never reconstruct a resident.
KINDS=("feces","detritus","carcass")
MAX_PARTICLES=96


def require_boundary(data):
    if (data["balance"]["boundaryMode"]!="open" or data["ecology"]["environment_enabled"] is not True
            or data["life"]["mode"]!="natural"):
        raise ValueError("shared detritus boundary")


def particle(item,index,source_index):
    if type(index) is not int or index<0 or type(source_index) is not int or source_index not in (0,1):
        raise ValueError("shared detritus identity")
    if not isinstance(item,dict) or set(item) not in ({"kind","amount","pos"},{"kind","amount","pos","sharedMeal"}) or item["kind"] not in KINDS:
        raise ValueError("shared detritus type")
    if "sharedMeal" in item:
        from .shared_capture_meal import valid
        if item["kind"]!="carcass" or valid(item["sharedMeal"])["phase"]!="donor": raise ValueError("capture meal donor particle")
    mass=stock.number(item["amount"],25)
    if mass<.001: raise ValueError("shared detritus mass")
    pos=item["pos"]
    if not isinstance(pos,dict) or set(pos)!={"$vec2"} or not isinstance(pos["$vec2"],list) or len(pos["$vec2"])!=2:
        raise ValueError("shared detritus position")
    px,py=pos["$vec2"]
    px=stock.number(px,1268);py=stock.number(py,690)
    if px<12 or py<35 or (source_index==0 and px<1165) or (source_index==1 and px>115):
        raise ValueError("shared detritus not at facing seam")
    arrival=deepcopy(item)
    arrival["pos"]={"$vec2":[24.0 if source_index==0 else 1256.0,py]}
    if "sharedMeal" in arrival: arrival["sharedMeal"]["phase"]="arrived"
    return {"index":index,"kind":item["kind"],"amount":mass,"before":deepcopy(item),"arrival":arrival}


def resolve_source_indices(rows,verified,*,allow_reindex=False):
    """Resolve exact particle values in a changing local organic pool.

    Automatic offers may outlive removals of unrelated earlier entries.
    No approximation of position, amount or kind is permitted. A relocated
    value must be unique, and a current entry may be consumed only once.
    Exact original indices remain authoritative when still valid.
    """
    selected=set();unresolved=[]
    for p in verified:
        i=p["index"]
        if i<len(rows) and rows[i]==p["before"]:
            selected.add(i)
        else:
            unresolved.append(p)
    if unresolved and not allow_reindex:
        raise ValueError("shared detritus source particle changed")
    for p in unresolved:
        matches=[i for i,row in enumerate(rows) if row==p["before"]]
        if len(matches)!=1 or matches[0] in selected:
            raise ValueError("shared detritus source particle changed or ambiguous")
        selected.add(matches[0])
    if len(selected)!=len(verified):
        raise ValueError("shared detritus source particle conflict")
    return sorted(selected,reverse=True)


def local_candidate(data,particles,*,source_index,direction,allow_reindex=False,allow_capture=False):
    """Debit exact local particles or admit them against current target capacity.

    Particle descriptors bind the original source index, type, mass and
    facing seam; receiver recomputes the arrival geometry. Indices are
    never interpreted as target indices. All-or-nothing, no input mutation.
    """
    if (type(source_index) is not int or source_index not in (0,1)
            or direction not in ("debit","credit","refund") or not isinstance(particles,list)
            or not 1<=len(particles)<=16):
        raise ValueError("shared detritus local identity")
    require_boundary(data);require_inventory(data)
    verified=[]
    for row in particles:
        if not isinstance(row,dict) or set(row)!={"index","kind","amount","before","arrival"}:
            raise ValueError("shared detritus particle schema")
        if "sharedMeal" in row["before"] and not allow_capture: raise ValueError("capture meal requires signed organic escrow")
        expected=particle(row["before"],row["index"],source_index)
        if row!=expected:
            raise ValueError("shared detritus particle binding")
        verified.append(expected)
    verified.sort(key=lambda row:row["index"])
    indices=[row["index"] for row in verified]
    if len(set(indices))!=len(indices):
        raise ValueError("shared detritus duplicate index")
    after=deepcopy(data);rows=after["ecology"]["detritus"]
    credit=direction in ("credit","refund");sign=1 if credit else -1
    if credit:
        if len(rows)+len(verified)>MAX_PARTICLES:
            raise ValueError("shared detritus target capacity")
        # Refund restores the original donor seam position, not the
        # opposite sea\'s arrival geometry or a stale particle index.
        rows.extend(deepcopy(p["before"] if direction=="refund" else p["arrival"]) for p in verified)
    else:
        for i in resolve_source_indices(rows,verified,allow_reindex=allow_reindex):
            rows.pop(i)
    mass=math.fsum(p["amount"] for p in verified)
    bal=after["balance"];r=bal["resourceLedger"];m=bal["materialLedger"];g=bal["sixPoolGate"]
    if credit: r["detritusAdded"]+=mass
    else: r["detritusExported"]=r.get("detritusExported",0)+mass
    m["externalInput" if credit else "externalOutput"]+=mass
    g["current"]+=sign*mass
    g["input" if credit else "output"]+=mass
    g["residual"]=g["current"]-(g["opening"]+g["input"]-g["output"])
    g["tolerance"]=max(.005,max(abs(g["input"]),abs(g["output"]))*1e-8)
    g["poolChecks"]["detritus"]["tolerance"]=max(.001,r["detritusAdded"]*1e-8)
    g["poolChecks"]["five"]["tolerance"]=max(.005,m["externalInput"]*1e-8)
    bal.pop("sixPoolShadow",None);after.pop("commitJournal",None)
    require_inventory(after);validate(after)
    if not close(g["current"]-data["balance"]["sixPoolGate"]["current"],sign*mass):
        raise ValueError("shared detritus conservation")
    return {"data":after,"particles":verified,"mass":mass,"direction":direction,
            "before":hash_snapshot(data),"after":hash_snapshot(after),"ecologyWrites":False}


def prepare(source,target,index,repo,*,source_index,now=None):
    # Retain the exact single-particle V1 proposal schema.
    result=prepare_batch(source,target,[index],repo,source_index=source_index,now=now)
    result["particle"]=result.pop("particles")[0]
    return result


def prepare_batch(source,target,indices,repo,*,source_index,now=None):
    if (type(source_index) is not int or source_index not in (0,1)
            or not isinstance(indices,list) or not 1<=len(indices)<=16
            or any(type(index) is not int for index in indices)
            or len(set(indices))!=len(indices)):
        raise ValueError("shared detritus identity")
    _,a=runtime.project(source,repo,now);_,b=runtime.project(target,repo,now)
    if a!=b or a["mode"]!="natural":
        raise ValueError("shared detritus descriptor")
    rows=source["data"]["ecology"]["detritus"]
    if any(not 0<=index<len(rows) for index in indices):
        raise ValueError("shared detritus index")
    particles=[particle(rows[i],i,source_index) for i in sorted(indices)]
    debit=local_candidate(source["data"],particles,source_index=source_index,direction="debit")
    credit=local_candidate(target["data"],particles,source_index=source_index,direction="credit")
    return {"sourceAfter":debit["data"],"targetAfter":credit["data"],"moved":debit["mass"],
            "particles":particles,"applyAllowed":False}
