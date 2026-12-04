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


def lane_direction(cfg,kind):
    """Infer a configured live lane's local role; fixed offers are legacy-only."""
    source,target=("discoverOfferPath","selectedBundlePath") if kind=="resident" else ("resourceDiscoverPath","resourceAutoTargetPath")
    if (source in cfg)==(target in cfg): return None
    return "source" if source in cfg else "target"


def validate_mesh_lanes(raw,owner,approved,path,*,policy=None,frame_path=None):
    """Validate the entire configured V4 generation, not only its digest.

    The mesh digest is a deterministic port-plan assertion, not listener
    reachability or distributed consensus. All four directed lanes per
    approved pair must match the same canonical generation. No network
    I/O or mutation is performed; legacy configurations do not use this gate.
    """
    from services import shared_contract as wire
    approved=set(approved)
    if owner in approved: raise ValueError("shared mesh owner in peer set")
    identities=sorted({owner,*approved})
    roster=wire.roster_digest(identities)
    if (not isinstance(raw,dict) or set(raw)!={"version","lanes","dynamicPeerAddresses","topologyRoster","topologyMesh"}
            or type(raw["version"]) is not int or raw["version"]!=3
            or raw["dynamicPeerAddresses"] is not True or raw["topologyRoster"]!=roster
            or raw["topologyMesh"]!=wire.mesh_digest(roster)
            or not isinstance(raw["lanes"],list) or len(raw["lanes"])!=4*len(approved)):
        raise ValueError("shared mesh generation completeness")
    # Automatic V4 uses the fixed base port committed by mesh_digest.
    index=identities.index(owner)
    expected={}
    for peer in approved:
        other=identities.index(peer)
        lo,hi=sorted((index,other))
        port=5100+4*(hi*(hi-1)//2+lo)
        left=index==lo
        expected[(peer,"resident","source" if left else "target")]=(port,None)
        expected[(peer,"resident","target" if left else "source")]=(port+2,None)
        expected[(peer,"resource","target" if left else "source")]=(port+1,1)
        expected[(peer,"resource","source" if left else "target")]=(port+3,0)
    reserved={Path(path).resolve()}
    if frame_path is not None:
        fp=Path(frame_path).resolve()
        if fp in reserved: raise ValueError("shared mesh config overlap")
        reserved.add(fp)
    result={}
    common=None
    for row in raw["lanes"]:
        if (not isinstance(row,dict) or set(row)!={"peer","kind","direction","config"}
                or not isinstance(row["config"],str) or not Path(row["config"]).is_absolute()):
            raise ValueError("shared mesh lane shape")
        identity=(row["peer"],row["kind"],row["direction"])
        if identity not in expected or identity in result:
            raise ValueError("shared mesh lane identity")
        lane_path=Path(row["config"]).resolve()
        if lane_path in reserved: raise ValueError("shared mesh lane path overlap")
        reserved.add(lane_path)
        cfg,net=delivery.config(Path(row["config"]),dynamic_addresses=True)
        port,source_index=expected[identity]
        peer,kind,direction=identity
        if (cfg["peerAddress"] is not None or cfg["port"]!=port or cfg["peerPort"]!=port
                or lane_direction(cfg,kind)!=direction):
            raise ValueError("shared mesh lane binding")
        if kind=="resource" and (cfg.get("resourceBoundary") is not True
                or cfg.get("resourceSourceIndex")!=source_index):
            raise ValueError("shared mesh resource seam")
        if kind=="resident" and direction=="target":
            side="right" if index<identities.index(peer) else "left"
            if cfg.get("entrySide")!=side: raise ValueError("shared mesh resident seam")
        endpoint=(cfg["address"],net)
        if common is None: common=endpoint
        if endpoint!=common: raise ValueError("shared mesh local endpoint")
        if policy is not None and (policy["enabled"] is not True or cfg["address"]!=policy["address"]
                or str(net)!=policy["network"]
                or policy["port"] in range(5100,5100+2*len(identities)*(len(identities)-1))):
            raise ValueError("shared mesh policy endpoint")
        for name in PATH_KEYS:
            if name in cfg:
                cache=Path(cfg[name]).resolve()
                if cache in reserved: raise ValueError("shared mesh cache overlap")
                reserved.add(cache)
        result[identity]=(cfg,net)
    if set(result)!=set(expected): raise ValueError("shared mesh missing lane")
    return result


def group_configurations(path,frame_path,fc,pins):
    """Explicit owner-configured topology. Every lane has one pinned peer.

    Each local/remote endpoint and durable invitation cache belongs to one
    lane. No LAN-discovered identity is promoted to mutation authority.
    """
    from services import shared_contract as wire, shared_identity as keys
    raw=frame.read_private(path,32768)
    if (not isinstance(raw,dict) or set(raw) not in ({"version","lanes"},{"version","lanes","dynamicPeerAddresses"},{"version","lanes","dynamicPeerAddresses","topologyRoster"},{"version","lanes","dynamicPeerAddresses","topologyRoster","topologyMesh"}) or type(raw["version"]) is not int
            or raw["version"] not in (2,3) or not isinstance(raw["lanes"],list)
            or not 1<=len(raw["lanes"])<=wire.MAX_PEERS*(4 if raw["version"]==3 else 2)
            or type(raw.get("dynamicPeerAddresses",False)) is not bool):
        raise ValueError("shared group configuration")
    if "topologyRoster" in raw and (raw["version"]!=3 or raw.get("dynamicPeerAddresses") is not True or not wire.hex64(raw["topologyRoster"])):
        raise ValueError("shared group roster evidence")
    if "topologyMesh" in raw and raw["topologyMesh"]!=wire.mesh_digest(raw["topologyRoster"]):
        raise ValueError("shared group mesh generation")
    trust=tls.Trust(frame.certificates(fc))
    owner=wire.identity(keys.device(fc["identityRoot"])[2])
    if owner in trust.pins or set(pins)!={owner,*trust.pins}:
        raise ValueError("shared group trust binding")
    if "topologyMesh" in raw:
        validate_mesh_lanes(raw,owner,trust.pins,path,frame_path=frame_path)
    reserved={Path(path).resolve(),Path(frame_path).resolve()}
    if len(reserved)!=2: raise ValueError("shared group config overlap")
    seen=set();local_endpoints=set();remote_endpoints=set();lanes=[]
    common_network=None;common_address=None
    directed=raw["version"]==3
    for row in raw["lanes"]:
        if (not isinstance(row,dict) or set(row)!=({"peer","kind","config","direction"} if directed else {"peer","kind","config"}) or row["peer"] not in trust.pins
                or row["kind"] not in ("resident","resource") or not isinstance(row["config"],str)
                or not Path(row["config"]).is_absolute()):
            raise ValueError("shared group lane")
        direction=row.get("direction")
        if directed and direction not in ("source","target"): raise ValueError("shared group direction")
        identity=(row["peer"],row["kind"],direction)
        if identity in seen: raise ValueError("shared group duplicate lane")
        seen.add(identity)
        cfg_path=Path(row["config"]).resolve()
        if cfg_path in reserved: raise ValueError("shared group configuration overlap")
        reserved.add(cfg_path)
        cfg,net=delivery.config(cfg_path,dynamic_addresses=directed and raw.get("dynamicPeerAddresses",False))
        if bool(set(cfg)&RESOURCE_KEYS)!=(row["kind"]=="resource"):
            raise ValueError("shared group lane kind mismatch")
        if directed and lane_direction(cfg,row["kind"])!=direction:
            raise ValueError("shared group lane direction mismatch")
        if common_network is None: common_network=net;common_address=cfg["address"]
        if net!=common_network or cfg["address"]!=common_address:
            raise ValueError("shared group local network mismatch")
        local=(cfg["address"],cfg["port"])
        remote=(row["peer"] if cfg["peerAddress"] is None else cfg["peerAddress"],cfg["peerPort"])
        if local in local_endpoints or remote in remote_endpoints:
            raise ValueError("shared group duplicate endpoint")
        local_endpoints.add(local);remote_endpoints.add(remote)
        for name in PATH_KEYS:
            if name in cfg:
                p=Path(cfg[name]).resolve()
                if p in reserved: raise ValueError("shared group cache path overlap")
                reserved.add(p)
        peer=row["peer"];pem=trust.certificates[peer][1]
        lane_fc={k:v for k,v in fc.items() if k not in ("peerCertificate","peerCertificates")}
        lane_fc["peerCertificate"]=pem
        lane_pins={owner:pins[owner],peer:pins[peer]}
        lanes.append((peer,row["kind"],cfg,net,lane_fc,lane_pins))
    return raw,lanes


def request_lane(runtime,owner,lanes,active,next_index):
    """A pending mailbox belongs to the exact offer, not just resource kind.

    If its peer is reconnecting, hold the lease/queue until the engine
    consumes or rejects the request. Never renew another peer's debit.
    """
    try: request=frame.read_private(Path(runtime)/"v2-frame-request.json",frame.REQUEST_LIMIT)
    except FileNotFoundError:
        for step in range(len(lanes)):
            index=(next_index+step)%len(lanes)
            if index in active: return index
        return None
    from services import shared_resource_journal
    offered=frame.request_offer(request);b=offered["body"]
    if owner not in (b["source"],b["target"]): return None
    peer=b["target"] if b["source"]==owner else b["source"]
    kind="resource" if request["kind"] in shared_resource_journal.KINDS else "resident"
    for index,(remote,lane_kind,*_) in enumerate(lanes):
        if (remote,lane_kind)==(peer,kind) and index in active and active[index][0].offered==offered:
            return index
    return None


def prepare_resident(master,cfg,net,fc,key,pins,repo,guard,*,new_offer_guard=None):
    if not guard(): raise ValueError("combined resident policy")
    if "selectedBundlePath" in cfg:
        fetch=(lambda:link.fetch_source_snapshot(fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),
            net,cfg["peerAddress"],cfg["peerPort"],allow_forwards=bool(cfg.get("forwardOffers")),return_hints=bool(cfg.get("forwardOffers") and cfg.get("returnOffers")),revisit_hints=bool(cfg.get("forwardOffers") and cfg.get("returnOffers")))) if cfg.get("fetchSourceSnapshot") else None
        recovered=delivery.recover_receiver_offer(cfg,net,fc,guard,"resident",master=master)
        if recovered is not None:
            offered=recovered;cfg={**cfg,"_recoveredCommittedOffer":True}
        else:
            if new_offer_guard is not None and not Path(cfg["selectedBundlePath"]).exists() and not new_offer_guard(): return None
            def selection_guard():
                return guard() and (new_offer_guard is None or Path(cfg["selectedBundlePath"]).exists() or new_offer_guard())
            selected=delivery.resolve_selected_bundle(master,cfg,key,pins,repo,fc["confirmation"],selection_guard,source_fetch=fetch)
            offered=selected["offer"]
    else:
        offered=delivery.resolve_bootstrap_offer(master,cfg,net,fc,guard)
    cfg={**cfg,"offer":offered}
    endpoint=link.Endpoint(master,fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),
        offered,net,repo,confirmation=fc["confirmation"])
    endpoint.policy_guard=guard
    endpoint.publish_source_snapshot=bool(cfg.get("publishSourceSnapshot"))
    endpoint.publish_forward_candidates=bool(cfg.get("allowForwardHandoff"))
    if cfg.get("publishTargetSnapshot") and not cfg.get("_recoveredCommittedOffer"):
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


def prepare_resources(master,cfg,net,fc,key,pins,repo,guard,*,new_offer_guard=None):
    if not guard(): raise ValueError("combined resource policy")
    if "resourceAutoTargetPath" in cfg:
        offered=delivery.resolve_auto_target(master,cfg,net,fc,key,pins,repo,guard,**({"new_offer_guard":new_offer_guard} if new_offer_guard is not None else {}))
    elif cfg.get("resourceCycle"):
        offered=delivery.bootstrap_resource_source(master,cfg,net,fc,repo,guard)
    else: offered=delivery.recover_donor_offer(master,cfg,fc,guard,"resource") or delivery.resolve_resource_offer(cfg,net,fc,guard)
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
    if kind in ("export","import","refuse","refund","cancel_expired"): return 0
    # Unknown commands never let either lane invalidate someone else's lease.
    return -1


def choose_lane(runtime,active,next_index):
    pending=mailbox_lane(runtime)
    if pending is not None:
        return pending if pending in active else None
    for i in (next_index,1-next_index):
        if i in active: return i
    return None


def bootstrap_order(count,cursor):
    return [(cursor+i)%count for i in range(count)] if count else []


def run(args,key,pins,fc):
    if os.environ.get("NEONOCEAN_SHARED_RESOURCE_FRAME")!="1":
        raise ValueError("combined resource frame opt-in required")
    from services import shared_contract as wire, shared_identity as keys
    owner=wire.identity(keys.public_key(key))
    raw=frame.read_private(args.delivery_config,32768)
    grouped="lanes" in raw
    if grouped:
        initial=group_configurations(args.delivery_config,args.frame_config,fc,pins)
        lanes=initial[1]
    else:
        if "peerCertificate" not in fc or len(pins)!=2:
            raise ValueError("legacy combined config requires one peer")
        initial=configurations(args.delivery_config,args.frame_config)
        peer=next(iter(set(pins)-{owner}))
        lanes=[(peer,kind,cfg,net,fc,pins) for kind,(cfg,net) in zip(("resident","resource"),initial[1:])]
    # Re-read canonical configs, not OpenSSL certificates and identity
    # keys, on every TLS handler and scheduling step. Retain resolved paths
    # as well as exact values so symlink retargeting cannot change a lane.
    config_paths=[Path(row["config"]) for row in raw["lanes"]] if grouped else [Path(raw[name]) for name in ("residentConfig","resourceConfig")]
    opening_paths=tuple(p.resolve() for p in config_paths)
    opening_configs=tuple(lane[2] for lane in lanes)
    worlds=Worlds(args.master);scope=worlds.context()
    control=shared_control.read(args.master)
    if control["paused"] or worlds.world_root(scope["worldId"]).resolve()!=args.world.resolve():
        raise ValueError("combined active world or pause")
    stop=threading.Event()
    def guard():
        try:
            if (stop.is_set() or not shared_control.revision_allowed(args.master,control)
                    or not shared_control.managed_runtime_allowed(os.environ) or not frame.policy_allowed(args.frame_config)
                    or worlds.context()!=scope or worlds.transitioning() or frame.read_config(args.frame_config)!=fc):
                return False
            return (frame.read_private(args.delivery_config,32768)==raw
                and tuple(p.resolve() for p in config_paths)==opening_paths
                and tuple(delivery.config(p,dynamic_addresses=grouped and raw["version"]==3 and raw.get("dynamicPeerAddresses",False))[0] for p in config_paths)==opening_configs)
        except ERRORS: return False
    signal.signal(signal.SIGTERM,lambda *_:stop.set())
    signal.signal(signal.SIGINT,lambda *_:stop.set())
    repo=Path(__file__).resolve().parents[1]
    active={};futures={};tokens={};bound_addresses={};next_index=0;bootstrap_cursor=0
    dynamic=grouped and raw.get("dynamicPeerAddresses",False)
    from services import shared_status
    def addresses(net):
        try: return shared_status.authenticated_addresses(args.runtime,scope,control["revision"],net)
        except (OSError,ValueError,KeyError,TypeError): return {}
    def new_neighbor(identity,net):
        if "topologyMesh" not in raw: return True
        try:
            from services import shared_membership, shared_term_journal as journal
            membership=shared_membership.require(key.parent,owner,set(pins))
            if os.environ.get("NEONOCEAN_SHARED_MEMBERSHIP_EPOCH",membership["epoch"])!=membership["epoch"]: return False
            retained=journal.read(key.parent,owner,set(pins))
            if retained is None or retained.get("membershipEpoch")!=membership["epoch"] or not journal.active_hold(key.parent,owner,retained): return False
            if not journal.activated(key.parent,owner,set(pins),membership["epoch"]): return False
            return shared_status.active_neighbor_authority(args.runtime,scope,control["revision"],net,owner,set(pins)-{owner},identity,mesh=raw["topologyMesh"],retained=retained,require_retained=True) is not None
        except ERRORS: return False
    bootstrap_limit=min(4,len(lanes))
    pool=concurrent.futures.ThreadPoolExecutor(max_workers=bootstrap_limit,thread_name_prefix="shared-bootstrap")
    def close_lane(i):
        # Revoke bootstrap/handler authority before closing the socket.
        tokens.pop(i,None);bound_addresses.pop(i,None)
        entry=active.pop(i,None)
        # Revoke only the pending debit lease for this lane.
        try:
            request=frame.read_private(args.runtime/"v2-frame-request.json",frame.REQUEST_LIMIT)
            offered=frame.request_offer(request)["body"]
            remote,kind,cfg,*_=lanes[i]
            # A reverse target lane must never revoke a source lane's lease.
            if lane_direction(cfg,kind)!="target" and request.get("kind")==("export" if kind=="resident" else "resource_debit") and offered["source"]==owner and offered["target"]==remote:
                (args.runtime/frame.EXPORT_LEASE).unlink(missing_ok=True)
        except ERRORS: pass
        if entry is not None:
            _,_,server,worker=entry
            server.close();worker.join(7)
    try:
        while guard():
            approved=frame.allowed_certificates(args.frame_config)
            observed=addresses(lanes[0][3]) if dynamic else {}
            for i in bootstrap_order(len(lanes),bootstrap_cursor):
                peer,kind,cfg,net,lane_fc,lane_pins=lanes[i]
                pem=lane_fc["peerCertificate"]
                address=observed.get(peer) if dynamic else cfg["peerAddress"]
                if i in bound_addresses and bound_addresses[i]!=address: close_lane(i)
                if pem not in approved or address is None:
                    close_lane(i)
                    # Drain cancelled bootstrap work before opening a new
                    # lane. Its captured token is permanently invalid.
                    if i in futures and (futures[i].cancel() or futures[i].done()):
                        futures.pop(i)
                    continue
                if i in active and not active[i][3].is_alive(): close_lane(i)
                if i in active: continue
                cfg={**cfg,"peerAddress":address}
                if i not in futures:
                    if len(futures)>=bootstrap_limit: continue
                    token=object();tokens[i]=token;bound_addresses[i]=address
                    def lane_guard(index=i,expected=token,certificate=pem,identity=peer,expected_address=address,network=net):
                        return (tokens.get(index) is expected and guard()
                            and certificate in frame.allowed_certificates(args.frame_config)
                            and (not dynamic or addresses(network).get(identity)==expected_address))
                    prepare=prepare_resident if kind=="resident" else prepare_resources
                    def invitation_guard(identity=peer,network=net): return new_neighbor(identity,network)
                    futures[i]=pool.submit(prepare,args.master,cfg,net,lane_fc,key,lane_pins,repo,lane_guard,
                        **({"new_offer_guard":invitation_guard} if "topologyMesh" in raw else {}))
                    bootstrap_cursor=(i+1)%len(lanes)
                    continue
                future=futures[i]
                if not future.done(): continue
                del futures[i]
                try:
                    prepared=future.result()
                    if prepared is None or i not in tokens or not guard(): continue
                    endpoint,active_cfg=prepared
                    if not endpoint.policy_guard(): continue
                    expected_role=lane_direction(cfg,kind)
                    if expected_role is not None and endpoint.role!=expected_role:
                        raise ValueError("combined lane role binding")
                    if endpoint.key!=key or endpoint.pins!=lane_pins or endpoint.scope!=scope:
                        raise ValueError("combined lane frame binding")
                    server=link.Listener(endpoint,cfg["address"],cfg["port"],peer_address=cfg["peerAddress"])
                    worker=threading.Thread(target=server.serve,daemon=True)
                    worker.start()
                    active[i]=(endpoint,active_cfg,server,worker)
                except ERRORS: continue
            try: i=request_lane(args.runtime,owner,lanes,active,next_index)
            except ERRORS: i=None
            if i is not None:
                endpoint,cfg,_,_=active[i]
                _,kind,_,net,lane_fc,_=lanes[i]
                try:
                    if kind=="resident":
                        rotate=delivery.delivery_step(endpoint,cfg,net,lane_fc,args.runtime,worlds)
                    else:
                        resource_link.tick(endpoint,cfg["peerAddress"],cfg["peerPort"],args.runtime)
                        rotate=delivery.advance_resource_cycle(endpoint,cfg,net,lane_fc,args.runtime)
                    if rotate: close_lane(i)
                except ERRORS:
                    (args.runtime/frame.EXPORT_LEASE).unlink(missing_ok=True)
                # Move the cursor even when a request was queued: pending
                # routing takes precedence, then the next lane gets a turn.
                next_index=(i+1)%len(lanes)
            stop.wait(1)
    finally:
        stop.set()
        for i in list(active): close_lane(i)
        pool.shutdown(wait=True,cancel_futures=True)
        (args.runtime/frame.EXPORT_LEASE).unlink(missing_ok=True)
