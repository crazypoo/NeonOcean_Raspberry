"""Detached transfer of one exact organic particle, no local decomposition.

Source export is distinct from scavenging, mineralization and overflow.
Old snapshots omit the optional export counter and retain their original
meaning. No automatic flow, packet transport or release authority.
"""
import math
from copy import deepcopy
from . import shared_runtime as runtime, shared_stock_plan as stock
from .shared_ledger_gate import require_inventory
from .shared_transfer_plan import close, hash_snapshot
from .world_store import validate

KINDS=("feces","detritus")
MAX_PARTICLES=96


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
    before=[source["data"],target["data"]]
    for d in before:
        if d["balance"]["boundaryMode"]!="open" or d["ecology"]["environment_enabled"] is not True:
            raise ValueError("shared detritus boundary")
    x,y=deepcopy(before)
    rows=x["ecology"]["detritus"];dest=y["ecology"]["detritus"]
    if any(not 0<=index<len(rows) for index in indices) or len(dest)+len(indices)>MAX_PARTICLES:
        raise ValueError("shared detritus capacity or index")
    particles=[]
    for index in sorted(indices):
        item=rows[index]
        if not isinstance(item,dict) or set(item)!={"kind","amount","pos"} or item["kind"] not in KINDS:
            raise ValueError("shared detritus type")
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
        particles.append({"index":index,"kind":item["kind"],"amount":mass,"before":deepcopy(item),"arrival":arrival})
    # Mutate detached copies only after every member passes admission.
    for index in sorted(indices,reverse=True):
        rows.pop(index)
    dest.extend(deepcopy(p["arrival"]) for p in particles)
    mass=math.fsum(p["amount"] for p in particles)
    for i,d in enumerate((x,y)):
        s=-1 if i==0 else 1
        bal=d["balance"];r=bal["resourceLedger"];m=bal["materialLedger"];g=bal["sixPoolGate"]
        if i==0:
            r["detritusExported"]=r.get("detritusExported",0)+mass
        else:
            r["detritusAdded"]+=mass
        m["externalInput" if i else "externalOutput"]+=mass
        g["current"]+=s*mass
        g["input" if i else "output"]+=mass
        g["residual"]=g["current"]-(g["opening"]+g["input"]-g["output"])
        g["tolerance"]=max(.005,max(abs(g["input"]),abs(g["output"]))*1e-8)
        g["poolChecks"]["detritus"]["tolerance"]=max(.001,r["detritusAdded"]*1e-8)
        g["poolChecks"]["five"]["tolerance"]=max(.005,m["externalInput"]*1e-8)
        bal.pop("sixPoolShadow",None);d.pop("commitJournal",None)
        require_inventory(d);validate(d)
        if not close(g["current"]-before[i]["balance"]["sixPoolGate"]["current"],s*mass):
            raise ValueError("shared detritus conservation")
    return {"sourceAfter":x,"targetAfter":y,"moved":mass,
            "particles":particles,"applyAllowed":False}
