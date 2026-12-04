"""Owner-only, bounded, on-demand lookup through a configured resident lane.

No network address, certificate, or peer identity is supplied by the phone.
Never hold a world writer lock over a remote request. No ecology writes.
"""
import os
import sqlite3
from pathlib import Path
from . import shared_control as control, shared_v2_frame as frame
from . import shared_v2_store as v2, shared_v2_capsule as cap
from . import shared_contract as wire, shared_tls as tls, shared_identity as keys
from . import shared_lifecycle_link as lifecycle, shared_status
from .worlds import Worlds
from .world_store import WorldStore

OP="shared_lifecycle_v1"
HISTORY_OP="shared_history_v1"

def configured(env):
    return bool(control.configured(env) and env.get("NEONOCEAN_SHARED_V2_FRAME_CONFIG")
                and env.get("NEONOCEAN_SHARED_V2_DELIVERY_CONFIG"))

def route(master,scope,id,env):
    if not configured(env) or not control.managed_runtime_allowed(env):
        raise ValueError("shared lifecycle unavailable")
    setting=control.read(master)
    if setting["paused"]: raise ValueError("shared lifecycle paused")
    worlds=Worlds(master)
    if worlds.transitioning() or worlds.context()!=scope: raise ValueError("shared lifecycle activation")
    root=worlds.world_root(scope["worldId"])
    fp=Path(env["NEONOCEAN_SHARED_V2_FRAME_CONFIG"])
    fc=frame.read_config(fp)
    if fc["worldRoot"]!=str(root.resolve()): raise ValueError("shared lifecycle world")
    key,owner,pub=keys.device(fc["identityRoot"])
    all_trust=tls.Trust(frame.certificates(fc))
    pins={owner:pub,**{p:bytes.fromhex(k) for p,k in all_trust.pins.items()}}
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,scope,key)
        event=v2.existing(store.db,id,"export")
        if event is None: raise ValueError("shared lifecycle export unavailable")
        capsule=event["capsule"];body,o=cap.read_capsule(capsule,pins)
        if o["source"]!=owner or body["sourceScope"]!=auth["scope"] or v2.latest_roles(v2.events(store.db,verify_resources=False)).get(o["subject"])!=(cap.generation(o),"export"):
            raise ValueError("shared lifecycle departure superseded")
        remote=o["target"]
        from .shared_v2_link import verify_receipt
        from . import shared_settlement as settlement
        receipt=settlement.private_read(v2.directory(root)/("v2-delivery-"+id+".json"))
        verify_receipt(receipt,capsule,o,pins)
    finally: store.close()
    pem=all_trust.certificates[remote][1]
    if pem not in frame.allowed_certificates(fp,env): raise ValueError("shared lifecycle peer denied")
    path=Path(env["NEONOCEAN_SHARED_V2_DELIVERY_CONFIG"])
    from deployment import shared_combined_delivery as combined, shared_v2_delivery as delivery
    raw=frame.read_private(path,32768)
    if "lanes" in raw:
        group,lanes=combined.group_configurations(path,fp,fc,pins)
        matches=[(cfg,net) for p,kind,cfg,net,*_ in lanes if p==remote and kind=="resident"
                 and (group["version"]==2 or combined.lane_direction(cfg,kind)=="source")]
        if len(matches)!=1: raise ValueError("shared lifecycle resident lane unavailable")
        cfg,net=matches[0]
        address=cfg["peerAddress"]
        if group.get("dynamicPeerAddresses"):
            address=shared_status.authenticated_addresses(Path(env["NEONOCEAN_RUNTIME_DIR"]),scope,setting["revision"],net).get(remote)
            if address is None: raise ValueError("shared lifecycle peer offline")
    else:
        if len(all_trust.pins)!=1: raise ValueError("shared lifecycle single lane peer")
        if "residentConfig" in raw or "resourceConfig" in raw:
            _,(cfg,net),_=combined.configurations(path,fp)
        else: cfg,net=delivery.config(path)
        if any(k in cfg for k in ("resourceOffer","resourceDiscoverPath","resourceAutoTargetPath")):
            raise ValueError("shared lifecycle resource lane")
        address=cfg["peerAddress"]
    return (fc["identityRoot"],pem,net,address,cfg["peerPort"],setting["revision"],cap.hash_value(capsule))


def command(master,cmd,scope,owner,env=os.environ):
    if not isinstance(owner,str) or not owner or not isinstance(cmd,dict) or set(cmd)!={"op","worldId","worldEpoch","id"} or cmd["op"]!=OP or any(type(cmd.get(k)) is not type(v) or cmd[k]!=v for k,v in scope.items()) or not wire.hex64(cmd["id"]):
        raise ValueError("shared lifecycle owner request")
    base={"version":1,**scope,"id":cmd["id"],"ecologyWrites":False}
    try:
        selected=route(master,scope,cmd["id"],env)
        identity,pem,net,address,port,_,_=selected
        proof=lifecycle.fetch(master,identity,tls.Trust([pem]),net,address,port,cmd["id"])
        if route(master,scope,cmd["id"],env)!=selected: raise ValueError("shared lifecycle route changed")
        b=proof["body"]
        # The phone receives a bounded verified projection, not keys or a
        # self-asserted death command. All signatures checked on the Pi.
        return {**base,"available":True,"subject":b["subject"],"generation":b["generation"],
                "state":b["state"],"death":None if b["death"] is None else {k:b["death"][k] for k in ("at","age","cause")}}
    except (OSError,EOFError,ValueError,KeyError,TypeError,AttributeError,sqlite3.Error,RecursionError):
        return {**base,"available":False}


def history(master,cmd,scope,owner,env=os.environ):
    """Keyset pages of current local departures with verified deliveries.
    A later query always revalidates the exact export; no page is a lease.
    """
    base={"op","worldId","worldEpoch"}
    if not isinstance(owner,str) or not owner or not isinstance(cmd,dict) or set(cmd) not in (base,base|{"before"}) or cmd["op"]!=HISTORY_OP or any(type(cmd.get(k)) is not type(v) or cmd[k]!=v for k,v in scope.items()):
        raise ValueError("shared history owner request")
    before=cmd.get("before")
    if "before" in cmd and (not isinstance(before,dict) or set(before)!={"sourceHead","id"} or type(before["sourceHead"]) is not int or not 1<=before["sourceHead"]<=2**53-1 or not wire.hex64(before["id"])):
        raise ValueError("shared history cursor")
    result={"version":1,**scope,"ecologyWrites":False}
    try:
        if not configured(env): raise ValueError("shared history unavailable")
        from .shared_leave_status import query
        opening=control.read(master)
        value=query(master,scope,env,paged=True,before=before)
        if value is None or not value.get("available") or control.read(master)!=opening:
            raise ValueError("shared history evidence changed")
        return {**result,"available":True,"departures":value["departures"],"next":value["next"]}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,RecursionError):
        return {**result,"available":False}
