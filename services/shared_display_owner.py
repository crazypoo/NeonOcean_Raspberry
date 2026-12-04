"""Owner-authenticated local physical display calibration.

The same LAN policy supplies approved identities. Opaque slots identify
screens in this device's editor, never authorize transport or ecology.
Compare-and-replace calibration is local, not a group configuration push.
"""
import hashlib
import os
from pathlib import Path
from . import shared_auto, shared_control as control, shared_display as display
from . import shared_identity as keys, shared_tls as tls
from .worlds import Worlds

OP="shared_layout_v1"
GEOMETRY={"originMm","activeMm","bezelMm","pixels"}


def configured(env):
    return bool(control.configured(env) and env.get("NEONOCEAN_SHARED_LAYOUT") and env.get("NEONOCEAN_SHARED_ROOT"))


def roster(env):
    policy,_,_=shared_auto.read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))
    if not policy["enabled"]: raise ValueError("display policy disabled")
    _,owner,_=keys.device(env["NEONOCEAN_SHARED_ROOT"])
    trust=tls.Trust(policy["certificates"])
    if owner in trust.pins: raise ValueError("display self peer")
    slots={hashlib.sha256(("NeonOcean-display-slot-v1:"+owner+":"+peer).encode("ascii")).hexdigest():peer
           for peer in sorted({owner,*trust.pins})}
    revision=hashlib.sha256("".join(sorted(slots)).encode("ascii")).hexdigest()
    return policy,owner,slots,revision


def projection(path,scope,owner,slots,roster_revision):
    current=display.read_config(path) if path.exists() or path.is_symlink() else None
    model=display.layout(current) if current is not None else None
    by_peer={r["peer"]:r for r in current["screens"]} if current else {}
    # Permit editing after membership changes, while retaining the prior
    # file revision for CAS. No geometry from removed peers is exposed.
    rows=[]
    for slot,peer in sorted(slots.items(),key=lambda item:(item[1]!=owner,item[0])):
        geometry={k:by_peer[peer][k] for k in GEOMETRY} if peer in by_peer else None
        rows.append({"slot":slot,"local":peer==owner,"geometry":geometry})
    return {"version":1,**scope,"ecologyWrites":False,"rosterRevision":roster_revision,
            "revision":model["revision"] if model else None,"screens":rows}


def command(master,cmd,scope,owner,env=os.environ):
    base={"op","worldId","worldEpoch"};write=base|{"revision","rosterRevision","screens"}
    if not configured(env) or not isinstance(owner,str) or not owner or not isinstance(cmd,dict) or cmd.get("op")!=OP or set(cmd) not in (base,write) or any(type(cmd.get(k)) is not type(v) or cmd[k]!=v for k,v in scope.items()):
        raise ValueError("display owner scope")
    worlds=Worlds(master)
    if worlds.transitioning() or worlds.context()!=scope: raise ValueError("display activation")
    path=Path(env["NEONOCEAN_SHARED_LAYOUT"])
    if not path.is_absolute(): raise ValueError("display path")
    # Scene dispatcher holds the world activation lock. This lock also
    # serializes the write against pause and supported trust-policy edits.
    if set(cmd)==base:
        opening=roster(env)
        value=projection(path,scope,*opening[1:])
        if worlds.transitioning() or worlds.context()!=scope or roster(env)!=opening:
            raise ValueError("display authority changed")
        return value
    with control.transaction_admission(master,env["NEONOCEAN_SHARED_POLICY"]) as admitted:
        if not admitted: raise ValueError("display control busy or paused")
        policy,local,slots,revision=roster(env)
        if cmd["rosterRevision"]!=revision or worlds.transitioning() or worlds.context()!=scope:
            raise ValueError("display roster changed")
        rows=cmd["screens"]
        if not isinstance(rows,list) or len(rows)!=len(slots):
            raise ValueError("display roster size")
        seen=set();screens=[]
        for row in rows:
            if not isinstance(row,dict) or set(row)!={"slot",*GEOMETRY} or not isinstance(row["slot"],str) or row["slot"] not in slots or row["slot"] in seen:
                raise ValueError("display screen slot")
            seen.add(row["slot"])
            screens.append({"peer":slots[row["slot"]],**{k:row[k] for k in GEOMETRY}})
        value={"version":1,"screens":screens}
        display.layout(value)
        if roster(env)!=(policy,local,slots,revision): raise ValueError("display trust changed")
        display.save_config(path,value,cmd["revision"])
        return projection(path,scope,local,slots,revision)
