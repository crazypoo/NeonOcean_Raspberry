"""Co-schedule resident and resource lanes for one explicitly trusted peer.

Separate TLS listeners and retained invitation caches, one local frame mailbox
and one lease writer. Bootstrap threads may discover or publish signed read-only
views; only this coordinator calls a lane's mutation scheduling step.
"""
import concurrent.futures
import os
import signal
import sqlite3
import threading
from pathlib import Path
from services import shared_v2_frame as frame, shared_v2_link as link
from services import shared_resource_link as resource_link, shared_resource_v2 as resource
from services import shared_control, shared_settlement as settlement, shared_tls as tls
from services.worlds import Worlds
from . import shared_v2_delivery as delivery

ERRORS=(OSError,EOFError,ValueError,sqlite3.Error,TypeError,KeyError,AttributeError)
RESOURCE_KEYS={"resourceOffer","resourceDiscoverPath","resourceAutoTargetPath"}
PATH_KEYS=("discoverOfferPath","selectedBundlePath","selectSourceSnapshotPath","targetSnapshotPath",
           "resourceDiscoverPath","resourceAutoTargetPath")


def configurations(path,frame_path):
    raw=settlement.private_read(path)
    if (not isinstance(raw,dict) or set(raw)!={"version","residentConfig","resourceConfig"}
            or type(raw["version"]) is not int or raw["version"]!=2):
        raise ValueError("combined delivery configuration")
    paths=[]
    for name in ("residentConfig","resourceConfig"):
        if not isinstance(raw[name],str) or not Path(raw[name]).is_absolute():
            raise ValueError("combined lane configuration path")
        paths.append(Path(raw[name]).resolve())
    reserved={Path(path).resolve(),Path(frame_path).resolve(),*paths}
    if len(reserved)!=4: raise ValueError("combined configuration overlap")
    resident,rnet=delivery.config(paths[0])
    resources,xnet=delivery.config(paths[1])
    if set(resident)&RESOURCE_KEYS or not set(resources)&RESOURCE_KEYS:
        raise ValueError("combined lane type")
    if (rnet!=xnet or resident["address"]!=resources["address"] or resident["peerAddress"]!=resources["peerAddress"]
            or resident["port"]==resources["port"] or resident["peerPort"]==resources["peerPort"]):
        raise ValueError("combined lanes require same peer and separate ports")
    for cfg in (resident,resources):
        for name in PATH_KEYS:
            if name in cfg:
                candidate=Path(cfg[name]).resolve()
                if candidate in reserved: raise ValueError("combined cache path overlap")
                reserved.add(candidate)
    return raw,(resident,rnet),(resources,xnet)


def prepare_resident(master,cfg,net,fc,key,pins,repo,guard):
    if not guard(): raise ValueError("combined resident policy")
    if "selectedBundlePath" in cfg:
        fetch=(lambda:link.fetch_source_snapshot(fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),
            net,cfg["peerAddress"],cfg["peerPort"])) if cfg.get("fetchSourceSnapshot") else None
        selected=delivery.resolve_selected_bundle(master,cfg,key,pins,repo,fc["confirmation"],guard,source_fetch=fetch)
        offered=selected["offer"]
    else:
        offered=delivery.resolve_bootstrap_offer(master,cfg,net,fc,guard)
    cfg={**cfg,"offer":offered}
    endpoint=link.Endpoint(master,fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),
        offered,net,repo,confirmation=fc["confirmation"])
    endpoint.policy_guard=guard
    endpoint.publish_source_snapshot=bool(cfg.get("publishSourceSnapshot"))
    if cfg.get("publishTargetSnapshot"):
        if endpoint.role!="target": raise ValueError("combined resident publisher role")
        def approved_bundle():
            if not guard(): raise ValueError("combined resident publisher policy")
            if "selectedBundlePath" in cfg:
                return frame.read_private(Path(cfg["selectedBundlePath"]),link.OFFER_BUNDLE_LIMIT)
            return {"offer":offered,"targetSnapshot":frame.read_private(Path(cfg["targetSnapshotPath"]),frame.REQUEST_LIMIT)}
        endpoint.bundle_provider=approved_bundle
    if cfg.get("fetchTargetSnapshot") and endpoint.role!="source" or cfg.get("refundRefused") and endpoint.role!="source" or cfg.get("refuseExpiredEscrow") and endpoint.role!="target":
        raise ValueError("combined resident role")
    return endpoint,cfg


def prepare_resources(master,cfg,net,fc,key,pins,repo,guard):
    if not guard(): raise ValueError("combined resource policy")
    if "resourceAutoTargetPath" in cfg:
        offered=delivery.resolve_auto_target(master,cfg,net,fc,key,pins,repo,guard)
    elif cfg.get("resourceCycle"):
        offered=delivery.bootstrap_resource_source(master,cfg,net,fc,repo,guard)
    else: offered=delivery.resolve_resource_offer(cfg,net,fc,guard)
    if offered is None: return None
    endpoint=resource_link.Endpoint(master,fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),
        offered,net,repo,confirmation=fc["confirmation"],policy_guard=guard)
    if "resourceDiscoverPath" in cfg and endpoint.role!="source":
        raise ValueError("combined resource donor role")
    if "resourceAutoTargetPath" in cfg and (endpoint.role!="target" or not resource.is_automatic(endpoint.offer)):
        raise ValueError("combined resource target role")
    if cfg.get("resourceCycle") and not resource.is_automatic(endpoint.offer):
        raise ValueError("combined resource cycle policy")
    if endpoint.offer.get("autoBoundary") and (not cfg.get("resourceBoundary") or endpoint.offer["sourceIndex"]!=cfg.get("resourceSourceIndex")):
        raise ValueError("combined resource topology")
    if cfg.get("resourceRefuseExpired") and endpoint.role!="target":
        raise ValueError("combined resource refusal role")
    endpoint.boundary_source_index=cfg["resourceSourceIndex"] if cfg.get("resourceBoundary") and endpoint.role=="source" else None
    endpoint.publish_inventory=bool(cfg.get("resourceCycle"))
    endpoint.refuse_expired=bool(cfg.get("resourceRefuseExpired"))
    return endpoint,cfg


def mailbox_lane(runtime):
    try: request=frame.read_private(Path(runtime)/"v2-frame-request.json",frame.REQUEST_LIMIT)
    except FileNotFoundError: return None
    from services import shared_resource_journal
    kind=request.get("kind")
    if kind in shared_resource_journal.KINDS: return 1
    if kind in ("export","import","refusal","refund","cancel_expired"): return 0
    # Unknown commands never let either lane invalidate someone else's lease.
    return -1


def choose_lane(runtime,active,next_index):
    pending=mailbox_lane(runtime)
    if pending is not None:
        return pending if pending in active else None
    for i in (next_index,1-next_index):
        if i in active: return i
    return None


def run(args,key,pins,fc):
    if os.environ.get("NEONOCEAN_SHARED_RESOURCE_FRAME")!="1":
        raise ValueError("combined resource frame opt-in required")
    initial=configurations(args.delivery_config,args.frame_config)
    raw,resident,resources=initial
    worlds=Worlds(args.master);scope=worlds.context()
    control=shared_control.read(args.master)
    if control["paused"] or worlds.world_root(scope["worldId"]).resolve()!=args.world.resolve():
        raise ValueError("combined active world or pause")
    stop=threading.Event()
    def guard():
        try:
            return (not stop.is_set() and shared_control.revision_allowed(args.master,control)
                and shared_control.managed_runtime_allowed(os.environ) and frame.policy_allowed(args.frame_config)
                and worlds.context()==scope and not worlds.transitioning()
                and settlement.private_read(args.frame_config)==fc
                and configurations(args.delivery_config,args.frame_config)==initial)
        except ERRORS: return False
    signal.signal(signal.SIGTERM,lambda *_:stop.set())
    signal.signal(signal.SIGINT,lambda *_:stop.set())
    repo=Path(__file__).resolve().parents[1]
    lanes=(resident,resources);preparers=(prepare_resident,prepare_resources)
    active={};futures={};next_index=0
    pool=concurrent.futures.ThreadPoolExecutor(max_workers=2,thread_name_prefix="shared-bootstrap")
    def close_lane(i):
        entry=active.pop(i,None)
        if entry is not None:
            _,_,server,worker=entry
            server.close();worker.join(7)
    try:
        while guard():
            for i,(cfg,net) in enumerate(lanes):
                if i in active and not active[i][3].is_alive(): close_lane(i)
                if i in active: continue
                if i not in futures:
                    futures[i]=pool.submit(preparers[i],args.master,cfg,net,fc,key,pins,repo,guard)
                    continue
                future=futures[i]
                if not future.done(): continue
                del futures[i]
                try:
                    prepared=future.result()
                    if prepared is None or not guard(): continue
                    endpoint,active_cfg=prepared
                    if endpoint.key!=key or endpoint.pins!=pins or endpoint.scope!=scope:
                        raise ValueError("combined lane frame binding")
                    server=link.Listener(endpoint,cfg["address"],cfg["port"],peer_address=cfg["peerAddress"])
                    worker=threading.Thread(target=server.serve,daemon=True)
                    worker.start()
                    active[i]=(endpoint,active_cfg,server,worker)
                except ERRORS: continue
            # Exactly one scheduler step per loop. A pending frame belongs
            # to its originating lane until the engine has removed it.
            try: i=choose_lane(args.runtime,active,next_index)
            except ERRORS: i=None
            if i is not None:
                endpoint,cfg,_,_=active[i]
                net=lanes[i][1]
                try:
                    if i==0:
                        rotate=delivery.delivery_step(endpoint,cfg,net,fc,args.runtime,worlds)
                    else:
                        resource_link.tick(endpoint,cfg["peerAddress"],cfg["peerPort"],args.runtime)
                        rotate=delivery.advance_resource_cycle(endpoint,cfg,net,fc,args.runtime)
                    if rotate: close_lane(i)
                except ERRORS:
                    (args.runtime/frame.EXPORT_LEASE).unlink(missing_ok=True)
                if mailbox_lane(args.runtime) is None: next_index=1-i
            stop.wait(1)
    finally:
        stop.set()
        for i in list(active): close_lane(i)
        pool.shutdown(wait=True,cancel_futures=True)
        (args.runtime/frame.EXPORT_LEASE).unlink(missing_ok=True)
