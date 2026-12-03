"""One explicitly provisioned V2 offer, automatic TLS delivery to idle frame.

Supervisor-owned subprocess. No phone IPC or write-enabled peer protocol.
Optional local provisioned target snapshot enables automatic export of one signed offer.
No discovery of new offers or automatic trust enrollment.
"""
import argparse
import ipaddress
import os
import signal
import sqlite3
import threading
import time
from pathlib import Path
from services import shared_v2_frame as frame, shared_v2_link as link
from services import shared_v2_store as v2, shared_settlement as settlement, shared_tls as tls
from services.worlds import Worlds
from services import shared_control

def config(path):
    cfg=settlement.private_read(path)
    required={"version","offer","network","address","port","peerAddress","peerPort"}
    if not isinstance(cfg,dict) or set(cfg) not in (required,required|{"targetSnapshotPath"}) or type(cfg["version"]) is not int or cfg["version"]!=2:
        raise ValueError("v2 delivery config")
    net=ipaddress.IPv4Network(cfg["network"],strict=True)
    for k in ("address","peerAddress"): link.peer.private_endpoint(cfg[k],net)
    for k in ("port","peerPort"):
        if type(cfg[k]) is not int or not 1<=cfg[k]<=65535: raise ValueError("v2 delivery port")
    if (cfg["address"],cfg["port"])==(cfg["peerAddress"],cfg["peerPort"]): raise ValueError("v2 self endpoint")
    if "targetSnapshotPath" in cfg and (not isinstance(cfg["targetSnapshotPath"],str) or not Path(cfg["targetSnapshotPath"]).is_absolute()):
        raise ValueError("v2 local target snapshot path")
    return cfg,net

def queue_provisioned_export(endpoint,cfg,runtime,control):
    """Only owner-provided private snapshots, never fetched through guest TLS.
    A matching signed offer and fresh lease authorize a single mailbox request;
    the engine repeats all eligibility and authority checks before committing.
    """
    from services import shared_v2_capsule as cap, shared_transfer_plan as plan
    path=cfg.get("targetSnapshotPath")
    if not path or endpoint.role!="source" or control["paused"] or not endpoint.policy_guard():
        return False
    offer=endpoint.offer
    if time.time()>=offer["expiresAt"] or not frame.export_lease_valid(runtime,cfg["offer"],endpoint.scope,control["revision"],endpoint.pins):
        return False
    snapshot=frame.read_private(Path(path),frame.REQUEST_LIMIT)
    if (snapshot["snapshotId"]!=offer["head"] or snapshot["savedAt"]!=offer["headSavedAt"]
            or plan.hash_snapshot(snapshot["data"])!=offer["headDigest"]):
        raise ValueError("v2 provisioned target snapshot mismatch")
    if not endpoint.policy_guard() or Worlds(endpoint.master).context()!=endpoint.scope:
        return False
    return frame.enqueue(runtime,{"kind":"export","offer":cfg["offer"],"targetSnapshot":snapshot})

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--master",type=Path,required=True)
    p.add_argument("--world",type=Path,required=True)
    p.add_argument("--runtime",type=Path,required=True)
    p.add_argument("--frame-config",type=Path,required=True)
    p.add_argument("--delivery-config",type=Path,required=True)
    a=p.parse_args()
    key,pins=frame.context(a.world,a.runtime,a.frame_config)
    fc=settlement.private_read(a.frame_config)
    cfg,net=config(a.delivery_config)
    worlds=Worlds(a.master)
    if worlds.world_root(worlds.context()["worldId"]).resolve()!=a.world.resolve(): raise ValueError("v2 delivery active world")
    e=link.Endpoint(a.master,fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),cfg["offer"],net,Path(__file__).resolve().parents[1],confirmation=fc["confirmation"])
    e.policy_guard=lambda: (shared_control.allowed(a.master) and shared_control.managed_runtime_allowed(os.environ) and frame.policy_allowed(a.frame_config))
    if e.key!=key or e.pins!=pins: raise ValueError("v2 delivery frame owner binding")
    stop=threading.Event()
    signal.signal(signal.SIGTERM,lambda *_:stop.set())
    signal.signal(signal.SIGINT,lambda *_:stop.set())
    server=None;worker=None
    try:
        while not stop.is_set():
            if not e.policy_guard(): return
            if config(a.delivery_config)[0]!=cfg or settlement.private_read(a.frame_config)!=fc or worlds.context()!=e.scope or worlds.world_root(worlds.context()["worldId"]).resolve()!=a.world.resolve() or worlds.transitioning(): return
            if server is None or not worker.is_alive():
                if server is not None: server.close();worker.join(7)
                server=None
                try:
                    server=link.Listener(e,cfg["address"],cfg["port"])
                    worker=threading.Thread(target=server.serve,daemon=True);worker.start()
                except OSError: pass
            # Refresh a local, short-lived lease only while the source has
            # not committed its debit. No network action writes world state.
            lease=a.runtime/frame.EXPORT_LEASE
            try:
                state=e.state()
                if e.role=="source" and state["phase"]=="waiting":
                    control=shared_control.read(a.master)
                    if os.environ.get("NEONOCEAN_RELEASE_ROOT") and "targetActivation" not in e.offer:
                        raise ValueError("v2 managed offer must bind target activation")
                    proof=e.probe_admission(cfg["peerAddress"],cfg["peerPort"])
                    if not e.policy_guard() or worlds.context()!=e.scope or shared_control.read(a.master)!=control:
                        raise ValueError("v2 lease scope changed")
                    frame.publish_export_lease(a.runtime,cfg["offer"],e.scope,control["revision"],proof=proof,pins=e.pins)
                    queue_provisioned_export(e,cfg,a.runtime,control)
                else:
                    lease.unlink(missing_ok=True)
                    e.tick(cfg["peerAddress"],cfg["peerPort"],frame_runtime=a.runtime)
            except (OSError,EOFError,ValueError,sqlite3.Error,TypeError,KeyError):
                lease.unlink(missing_ok=True)
            stop.wait(2)
    finally:
        (a.runtime/frame.EXPORT_LEASE).unlink(missing_ok=True)
        if server is not None: server.close();worker.join(7)

if __name__=="__main__": main()
