"""One explicitly provisioned V2 offer, automatic TLS delivery to idle frame.

Supervisor-owned subprocess. No phone IPC or write-enabled peer protocol.
Optional local provisioned target snapshot enables automatic export of one signed offer.
Optional owner-approved target snapshot distribution over pinned escrow TLS.
Discover one published offer on a configured trusted peer; persist it before debit.
No automatic trust enrollment or unrestricted LAN snapshot discovery.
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

def config(path,*,dynamic_addresses=False):
    cfg=settlement.private_read(path)
    required={"version","network","address","port","peerAddress","peerPort"}
    if not isinstance(cfg,dict) or (not required<=set(cfg) or set(cfg)-required-{"resourceOffer","resourceDiscoverPath","resourceAutoTargetPath","resourceSourceIndex","resourceCycle","resourceRefuseExpired","resourceBoundary","offer","targetSnapshotPath","publishTargetSnapshot","fetchTargetSnapshot","discoverOfferPath","selectSourceSnapshotPath","selectedBundlePath","cycleOffers","publishSourceSnapshot","fetchSourceSnapshot","refundRefused","refuseExpiredEscrow","returnOffers","entrySide","pursuitOnly","breedingOnly","allowBreedingHandoff","forwardOffers","allowForwardHandoff","ecologyCycle"}) or type(cfg["version"]) is not int or cfg["version"]!=2:
        raise ValueError("v2 delivery config")
    net=ipaddress.IPv4Network(cfg["network"],strict=True)
    link.peer.private_endpoint(cfg["address"],net)
    if cfg["peerAddress"] is None:
        if not dynamic_addresses: raise ValueError("v2 unresolved peer requires authenticated dynamic group")
    else:
        link.peer.private_endpoint(cfg["peerAddress"],net)
    for k in ("port","peerPort"):
        if type(cfg[k]) is not int or not 1<=cfg[k]<=65535: raise ValueError("v2 delivery port")
    if (cfg["address"],cfg["port"])==(cfg["peerAddress"],cfg["peerPort"]): raise ValueError("v2 self endpoint")
    if set(cfg)&{"resourceOffer","resourceDiscoverPath","resourceAutoTargetPath","resourceSourceIndex","resourceCycle","resourceRefuseExpired","resourceBoundary"}:
        extras=set(cfg)-required
        if "resourceRefuseExpired" in cfg and type(cfg["resourceRefuseExpired"]) is not bool:
            raise ValueError("resource refusal policy flag")
        if extras in ({"resourceOffer"},{"resourceOffer","resourceRefuseExpired"}) and isinstance(cfg["resourceOffer"],dict):
            return cfg,net
        if (extras=={"resourceDiscoverPath","resourceCycle","resourceBoundary","resourceSourceIndex"} and cfg["resourceCycle"] is True
                and cfg["resourceBoundary"] is True and type(cfg["resourceSourceIndex"]) is int and cfg["resourceSourceIndex"] in (0,1)
                and isinstance(cfg["resourceDiscoverPath"],str) and Path(cfg["resourceDiscoverPath"]).is_absolute()):
            return cfg,net
        if (extras in ({"resourceDiscoverPath"},{"resourceDiscoverPath","resourceCycle"})
                and isinstance(cfg["resourceDiscoverPath"],str) and Path(cfg["resourceDiscoverPath"]).is_absolute()
                and ("resourceCycle" not in cfg or type(cfg["resourceCycle"]) is bool)):
            return cfg,net
        if (extras-{"resourceRefuseExpired"} in ({"resourceAutoTargetPath","resourceSourceIndex"},{"resourceAutoTargetPath","resourceSourceIndex","resourceBoundary"}) and cfg.get("resourceBoundary",True) is True and isinstance(cfg["resourceAutoTargetPath"],str)
                and Path(cfg["resourceAutoTargetPath"]).is_absolute() and type(cfg["resourceSourceIndex"]) is int
                and cfg["resourceSourceIndex"] in (0,1)):
            return cfg,net
        raise ValueError("resource delivery configuration must be exclusive")
    if "targetSnapshotPath" in cfg and (not isinstance(cfg["targetSnapshotPath"],str) or not Path(cfg["targetSnapshotPath"]).is_absolute()):
        raise ValueError("v2 local target snapshot path")
    for flag in ("publishTargetSnapshot","fetchTargetSnapshot","cycleOffers","publishSourceSnapshot","fetchSourceSnapshot","refundRefused","refuseExpiredEscrow","returnOffers","pursuitOnly","breedingOnly","allowBreedingHandoff","forwardOffers","allowForwardHandoff","ecologyCycle"):
        if flag in cfg and type(cfg[flag]) is not bool: raise ValueError("v2 snapshot distribution flag")
    if cfg.get("publishTargetSnapshot") and (not (cfg.get("targetSnapshotPath") or cfg.get("selectedBundlePath")) or cfg.get("fetchTargetSnapshot")):
        raise ValueError("v2 snapshot distribution role")
    if cfg.get("fetchTargetSnapshot") and cfg.get("targetSnapshotPath"):
        raise ValueError("v2 snapshot source ambiguous")
    if sum(k in cfg for k in ("offer","discoverOfferPath","selectedBundlePath"))!=1:
        raise ValueError("v2 exactly one offer source")
    if "discoverOfferPath" in cfg:
        value=cfg["discoverOfferPath"]
        if not isinstance(value,str) or not Path(value).is_absolute() or not cfg.get("fetchTargetSnapshot"):
            raise ValueError("v2 discovery cache configuration")
    if ("selectSourceSnapshotPath" in cfg or bool(cfg.get("fetchSourceSnapshot")))!=("selectedBundlePath" in cfg):
        raise ValueError("v2 selection cache configuration")
    if cfg.get("fetchSourceSnapshot") and "selectSourceSnapshotPath" in cfg:
        raise ValueError("v2 source snapshot provider ambiguous")
    if cfg.get("publishSourceSnapshot") and ("discoverOfferPath" not in cfg or cfg.get("fetchSourceSnapshot")):
        raise ValueError("v2 source publisher role")
    if "selectedBundlePath" in cfg:
        if not cfg.get("publishTargetSnapshot") or cfg.get("targetSnapshotPath") or cfg.get("fetchTargetSnapshot"):
            raise ValueError("v2 selection publisher role")
        for name in ("selectSourceSnapshotPath","selectedBundlePath"):
            if name in cfg and (not isinstance(cfg[name],str) or not Path(cfg[name]).is_absolute()):
                raise ValueError("v2 selection path")
    # Explicit opt-in to live source exchange already authorizes a repeating
    # configured pair. Preserve the operator's explicit one-shot choice.
    if cfg.get("publishSourceSnapshot") or cfg.get("fetchSourceSnapshot"):
        cfg.setdefault("cycleOffers",True)
    if cfg.get("cycleOffers") and not ("selectedBundlePath" in cfg or "discoverOfferPath" in cfg):
        raise ValueError("v2 offer cycling requires durable cache")
    if cfg.get("returnOffers") and "selectedBundlePath" not in cfg:
        raise ValueError("v2 return selection role")
    if "entrySide" in cfg and (cfg["entrySide"] not in ("left","right") or "selectedBundlePath" not in cfg):
        raise ValueError("v2 entry side selection role")
    if cfg.get("pursuitOnly") and ("entrySide" not in cfg or "selectedBundlePath" not in cfg or cfg.get("returnOffers")):
        raise ValueError("v2 pursuit selection requires first-transfer seam")
    if cfg.get("breedingOnly") and ("entrySide" not in cfg or "selectedBundlePath" not in cfg or cfg.get("returnOffers") or cfg.get("pursuitOnly")):
        raise ValueError("v2 breeding selection requires first-transfer seam")
    if cfg.get("ecologyCycle") and not (cfg.get("entrySide") and cfg.get("selectedBundlePath")
            and cfg.get("fetchSourceSnapshot") and cfg.get("cycleOffers")
            and not cfg.get("pursuitOnly") and not cfg.get("breedingOnly")):
        raise ValueError("v2 ecology cycle requires live source and repeating seam selection")
    if cfg.get("allowBreedingHandoff") and not (cfg.get("targetSnapshotPath") or cfg.get("fetchTargetSnapshot")):
        raise ValueError("v2 breeding donor requires target snapshot")
    if cfg.get("forwardOffers") and not (cfg.get("fetchSourceSnapshot") and cfg.get("selectedBundlePath") and cfg.get("entrySide")):
        raise ValueError("v2 onward selection requires live signed source snapshot and seam")
    if cfg.get("allowForwardHandoff") and not (cfg.get("publishSourceSnapshot") and cfg.get("discoverOfferPath") and cfg.get("fetchTargetSnapshot")):
        raise ValueError("v2 onward donor requires live configured publication")
    return cfg,net

def retire_completed_cache(path,expected,offer,proof,replacement=None):
    """Preserve previous cache and terminal proof before removing/replacing it.

    Called only by the single supervisor delivery worker, after validating
    durable terminal state. Crash before replacement leaves old cache
    intact; crash after replacement retains the exact old record.
    """
    from services import shared_v2_capsule as cap, shared_transaction as tx, shared_identity as keys
    from services.shared_independent_release import atomic_private
    path=Path(path)
    history=keys.private_dir(path.parent/(path.name+".history"))
    archive=history/(offer["body"]["id"]+".json")
    limit=link.OFFER_BUNDLE_LIMIT+cap.LIMIT+8192
    if frame.read_private(path,link.OFFER_BUNDLE_LIMIT)!=expected:
        raise ValueError("v2 completed cache changed")
    record={"cache":expected,"proof":proof}
    if archive.exists() or archive.is_symlink():
        if frame.read_private(archive,limit)!=record: raise ValueError("v2 completed cache archive conflict")
    else:
        # Retain complete terminal invitation history; no fixed lifetime count cap.
        atomic_private(archive,tx.canonical(record))
    if replacement is None:
        path.unlink()
        settlement.sync_dir(path.parent)
    else:
        atomic_private(path,tx.canonical(replacement))

def advance_completed_cycle(endpoint,cfg,net,fc,phase):
    """Advance only after the exact imported receipt is durable on both sides."""
    if not cfg.get("cycleOffers") or not endpoint.policy_guard(): return False
    state=endpoint.state()
    if state["phase"]!=phase: return False
    if endpoint.role=="target" and phase in ("imported","refused") and "selectedBundlePath" in cfg:
        confirm=endpoint.confirm_delivered if phase=="imported" else endpoint.confirm_refunded
        proof=confirm(cfg["peerAddress"],cfg["peerPort"])
        path=Path(cfg["selectedBundlePath"])
        if cfg.get("_recoveredCommittedOffer"):
            # The original target snapshot is not needed for committed escrow.
            # Both terminal records survive in the signed journal. Never
            # fabricate a historical snapshot or delete a newly created cache.
            if path.exists() or path.is_symlink(): raise ValueError("v2 recovered cache conflict")
            return endpoint.policy_guard() and endpoint.state()==state
        bundle=frame.read_private(path,link.OFFER_BUNDLE_LIMIT)
        link.validate_bundle(bundle,endpoint.offered,endpoint.pins)
        if not endpoint.policy_guard() or endpoint.state()!=state: return False
        retire_completed_cache(path,bundle,endpoint.offered,proof)
        return True
    if endpoint.role=="target" and phase=="waiting" and "selectedBundlePath" in cfg:
        # Cancellation is proved by the source; expiry alone is never evidence.
        proof=endpoint.confirm_cancelled(cfg["peerAddress"],cfg["peerPort"])
        path=Path(cfg["selectedBundlePath"])
        bundle=frame.read_private(path,link.OFFER_BUNDLE_LIMIT)
        link.validate_bundle(bundle,endpoint.offered,endpoint.pins)
        if not endpoint.policy_guard() or endpoint.state()!=state: return False
        retire_completed_cache(path,bundle,endpoint.offered,proof)
        return True
    if endpoint.role=="source" and phase in ("delivered","cancelled","refunded") and "discoverOfferPath" in cfg:
        replacement=link.discover_offer(fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),net,cfg["peerAddress"],cfg["peerPort"],accept_expired=True)
        if replacement["body"]["id"]==endpoint.id: return False
        if not endpoint.policy_guard() or endpoint.state()!=state: return False
        proof=state["receipt"]
        if phase=="cancelled":
            from services.world_store import WorldStore
            root=Worlds(endpoint.master).world_root(endpoint.scope["worldId"])
            store=WorldStore(root,readonly=True)
            try:
                store.db.execute("BEGIN")
                enrollment=v2.owner_scope(store,endpoint.scope,endpoint.key)
                proof=v2.cancelled_offer(root,enrollment,endpoint.offered,endpoint.pins)
            finally: store.close()
            if proof is None: raise ValueError("v2 missing cancellation proof")
        retire_completed_cache(Path(cfg["discoverOfferPath"]),endpoint.offered,endpoint.offered,proof,replacement)
        return True
    return False

def resolve_selected_bundle(master,cfg,key,pins,repo,confirmation,policy_guard,*,source_fetch=None):
    """One durable owner-local selection, before any network publication."""
    import tempfile
    import secrets
    from services import shared_identity as keys, shared_contract as wire, shared_transaction as tx
    path=Path(cfg["selectedBundlePath"])
    keys.private_dir(path.parent)
    if not policy_guard(): raise ValueError("v2 sharing paused")
    try:
        bundle=frame.read_private(path,link.OFFER_BUNDLE_LIMIT)
    except FileNotFoundError:
        source=next(iter(set(pins)-{wire.identity(keys.public_key(key))}))
        snapshot=source_fetch() if source_fetch is not None else frame.read_private(Path(cfg["selectSourceSnapshotPath"]),frame.REQUEST_LIMIT)
        from services import shared_ownership_trail as trail
        historical_trust=trail.trust_view(pins) if any(isinstance(ref,dict) and "trail" in ref for ref in snapshot.get("returnCandidates",{}).values()) else None
        bundle=v2.select_offer(master,key,source,snapshot,secrets.token_hex(32),repo,confirmation=confirmation,allow_returns=bool(cfg.get("returnOffers")),entry_side=cfg.get("entrySide"),pursuit_only=bool(cfg.get("pursuitOnly")),breeding_only=bool(cfg.get("breedingOnly")),allow_forwards=bool(cfg.get("forwardOffers")),ecology_cycle=bool(cfg.get("ecologyCycle")),historical_pins=historical_trust[0] if historical_trust else None)
        if historical_trust is not None and trail.trust_view(pins)!=historical_trust:
            raise ValueError("historical selection trust changed")
        if bundle is None: raise ValueError("v2 no eligible candidate")
        if not policy_guard(): raise ValueError("v2 sharing paused")
        raw=tx.canonical(bundle)
        if len(raw)>link.OFFER_BUNDLE_LIMIT: raise ValueError("v2 selected bundle size")
        fd,tmp=tempfile.mkstemp(prefix=".selected-",dir=path.parent)
        try:
            with os.fdopen(fd,"wb") as stream:
                stream.write(raw);stream.flush();os.fsync(stream.fileno())
            try: os.link(tmp,path)
            except FileExistsError: pass
            settlement.sync_dir(path.parent)
        finally: Path(tmp).unlink(missing_ok=True)
        bundle=frame.read_private(path,link.OFFER_BUNDLE_LIMIT)
    link.validate_bundle(bundle,bundle["offer"],pins)
    return bundle

def resolve_offer(cfg,net,fc,policy_guard):
    """Persist a discovered offer before the worker may queue a debit.

    Never replace a previously persisted offer on expiry: a committed
    in-transit capsule may still need exactly that offer after restart.
    """
    if "offer" in cfg: return cfg["offer"]
    from services import shared_identity as keys
    path=Path(cfg["discoverOfferPath"])
    keys.private_dir(path.parent)
    if not policy_guard(): raise ValueError("v2 sharing paused")
    from services import shared_v2_capsule as cap
    try: return settlement.private_read(path,limit=cap.LIMIT)
    except FileNotFoundError: pass
    offered=link.discover_offer(fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),net,cfg["peerAddress"],cfg["peerPort"],accept_expired=bool(cfg.get("cycleOffers")))
    if not policy_guard(): raise ValueError("v2 sharing paused")
    settlement.put_once(path.parent,path.name,offered,limit=cap.LIMIT)
    return offered

def recover_donor_offer(master,cfg,fc,policy_guard,kind):
    """Rebuild a missing donor cache from exact already-debited evidence."""
    from services import shared_escrow_recovery as recovery, shared_identity as keys
    name="discoverOfferPath" if kind=="resident" else "resourceDiscoverPath"
    if name not in cfg: return None
    path=Path(cfg[name])
    if path.exists() or path.is_symlink(): return None
    if not policy_guard(): raise ValueError("escrow recovery policy")
    key,owner,pub=keys.device(fc["identityRoot"])
    trust=tls.Trust([fc["peerCertificate"]])
    remote=next(iter(trust.pins));pins={owner:pub,remote:bytes.fromhex(trust.pins[remote])}
    payload=recovery.pending(master,key,pins,remote,kind)
    offered=recovery.read_payload(payload,kind,owner,remote,pins)
    if offered is None: return None
    if not policy_guard(): raise ValueError("escrow recovery policy changed")
    if kind=="resource": return cache_resource_offer(path,offered)
    from services import shared_v2_capsule as cap
    keys.private_dir(path.parent)
    settlement.put_once(path.parent,path.name,offered,limit=cap.LIMIT)
    return settlement.private_read(path,limit=cap.LIMIT)


def recover_receiver_offer(cfg,net,fc,policy_guard,kind,*,master=None):
    """A missing receiver cache is not proof that the donor never debited."""
    from services import shared_escrow_recovery as recovery
    if not policy_guard(): raise ValueError("escrow recovery policy")
    name="selectedBundlePath" if kind=="resident" else "resourceAutoTargetPath"
    if name not in cfg or (kind=="resident" and not cfg.get("fetchSourceSnapshot")): return None
    path=Path(cfg[name])
    if path.exists() or path.is_symlink(): return None
    trust=tls.Trust([fc["peerCertificate"]])
    target_scope=None
    opening=None
    if master is not None:
        from services import shared_identity as keys, shared_v2_store as v2
        from services.world_store import WorldStore
        worlds=Worlds(master);opening=worlds.context()
        if worlds.transitioning(): raise ValueError("escrow recovery transitioning")
        key,_,_=keys.device(fc["identityRoot"])
        store=WorldStore(worlds.world_root(opening["worldId"]),readonly=True)
        try:
            store.db.execute("BEGIN")
            target_scope=v2.owner_scope(store,opening,key)["scope"]
        finally: store.close()
    offered=recovery.fetch(fc["identityRoot"],trust,net,cfg["peerAddress"],cfg["peerPort"],kind,
                           target_scope=target_scope)
    if not policy_guard() or (opening is not None and (worlds.context()!=opening or worlds.transitioning())):
        raise ValueError("escrow recovery policy or world changed")
    return offered


def resolve_bootstrap_offer(master,cfg,net,fc,policy_guard):
    restored=recover_donor_offer(master,cfg,fc,policy_guard,"resident")
    if restored is not None: return restored
    if not cfg.get("publishSourceSnapshot") or Path(cfg["discoverOfferPath"]).exists():
        return resolve_offer(cfg,net,fc,policy_guard)
    endpoint=link.SnapshotEndpoint(master,fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),net,policy_guard)
    endpoint.publish_forward_candidates=bool(cfg.get("allowForwardHandoff"))
    listener=link.Listener(endpoint,cfg["address"],cfg["port"],peer_address=cfg["peerAddress"])
    thread=threading.Thread(target=listener.serve,daemon=True);thread.start()
    try:
        deadline=time.monotonic()+25
        while time.monotonic()<deadline and policy_guard():
            try: return resolve_offer(cfg,net,fc,policy_guard)
            except (OSError,EOFError,ValueError): time.sleep(1)
        raise ValueError("v2 bootstrap offer unavailable")
    finally:
        listener.close();thread.join(7)

def queue_provisioned_export(endpoint,cfg,runtime,control):
    """Only owner-provided or explicitly enabled pinned escrow snapshots.
    A matching signed offer and fresh lease authorize a single mailbox request;
    the engine repeats all eligibility and authority checks before committing.
    """
    from services import shared_v2_capsule as cap, shared_transfer_plan as plan
    path=cfg.get("targetSnapshotPath")
    if (not path and not cfg.get("fetchTargetSnapshot")) or endpoint.role!="source" or control["paused"] or not endpoint.policy_guard():
        return False
    offer=endpoint.offer
    if "breedingTarget" in offer and not cfg.get("allowBreedingHandoff"): return False
    from services.shared_ownership_trail import historical
    if (any(k in offer for k in ("forwardOf","retryOf")) or historical(offer)) and not cfg.get("allowForwardHandoff"): return False
    if time.time()>=offer["expiresAt"] or not frame.export_lease_valid(runtime,cfg["offer"],endpoint.scope,control["revision"],endpoint.pins):
        return False
    if (runtime/"v2-frame-request.json").exists(): return False
    if path:
        snapshot=frame.read_private(Path(path),frame.REQUEST_LIMIT)
        if (snapshot["snapshotId"]!=offer["head"] or snapshot["savedAt"]!=offer["headSavedAt"]
                or plan.hash_snapshot(snapshot["data"])!=offer["headDigest"]):
            raise ValueError("v2 provisioned target snapshot mismatch")
    else:
        bundle=endpoint.fetch_bundle(cfg["peerAddress"],cfg["peerPort"])
        snapshot=link.validate_bundle(bundle,cfg["offer"],endpoint.pins)
    if not frame.export_lease_valid(runtime,cfg["offer"],endpoint.scope,control["revision"],endpoint.pins): return False
    if not endpoint.policy_guard() or Worlds(endpoint.master).context()!=endpoint.scope:
        return False
    return frame.enqueue(runtime,{"kind":"export","offer":cfg["offer"],"targetSnapshot":snapshot})

def delivery_step(endpoint,cfg,net,fc,runtime,worlds):
    """One bounded owner-worker cycle; authoritative writes remain frame-owned.

    Resolve existing escrow before admitting another offer. A busy mailbox
    does not trigger another native candidate or target snapshot download.
    Receipt retrieval is independent of the mailbox, because it only records
    evidence of an already committed remote import.
    """
    lease=runtime/frame.EXPORT_LEASE
    mailbox=runtime/"v2-frame-request.json"
    try:
        if not endpoint.policy_guard() or worlds.context()!=endpoint.scope:
            lease.unlink(missing_ok=True)
            return False
        state=endpoint.state()
        phase=state["phase"]
        address,port=cfg["peerAddress"],cfg["peerPort"]
        if endpoint.role=="source" and phase=="waiting":
            control=shared_control.read(endpoint.master)
            if control["paused"]:
                lease.unlink(missing_ok=True)
                return False
            if time.time()>=endpoint.offer["expiresAt"]:
                lease.unlink(missing_ok=True)
                if not mailbox.exists() and endpoint.policy_guard():
                    frame.enqueue(runtime,{"kind":"cancel_expired","offer":cfg["offer"]})
                return False
            if not frame.dynamic_peer_available(runtime,endpoint.offered,endpoint.scope,control["revision"],"resident"):
                lease.unlink(missing_ok=True)
                return False
            if mailbox.exists():
                # A pending export still requires a fresh lease at commit;
                # renew only the current offer, without downloading again.
                pending=frame.read_private(mailbox,frame.REQUEST_LIMIT)
                if pending.get("kind")!="export" or pending.get("offer")!=cfg["offer"]:
                    lease.unlink(missing_ok=True)
                    return False
            if os.environ.get("NEONOCEAN_RELEASE_ROOT") and "targetActivation" not in endpoint.offer:
                raise ValueError("v2 managed offer must bind target activation")
            proof=endpoint.probe_admission(address,port)
            if not endpoint.policy_guard() or worlds.context()!=endpoint.scope or shared_control.read(endpoint.master)!=control:
                raise ValueError("v2 lease scope changed")
            frame.publish_export_lease(runtime,cfg["offer"],endpoint.scope,control["revision"],proof=proof,pins=endpoint.pins)
            if not mailbox.exists():
                queue_provisioned_export(endpoint,cfg,runtime,control)
            return False
        lease.unlink(missing_ok=True)
        if endpoint.role=="source" and phase=="in_transit":
            # Prefer a committed import receipt over attempting a refund.
            state=endpoint.tick(address,port,frame_runtime=runtime,refuse_expired=False)
            if state["phase"]=="in_transit" and cfg.get("refundRefused") and not mailbox.exists():
                try: proof=endpoint.fetch_refusal(address,port)
                except (OSError,EOFError,ValueError): proof=None
                if proof is not None and endpoint.policy_guard() and endpoint.state()==state:
                    frame.enqueue(runtime,{"kind":"refund","capsule":state["capsule"],"proof":proof})
        elif endpoint.role=="target" and phase=="waiting" and not mailbox.exists():
            endpoint.tick(address,port,frame_runtime=runtime,refuse_expired=bool(cfg.get("refuseExpiredEscrow")))
        if not mailbox.exists() and endpoint.policy_guard():
            return advance_completed_cycle(endpoint,cfg,net,fc,endpoint.state()["phase"])
        return False
    except (OSError,EOFError,ValueError,sqlite3.Error,TypeError,KeyError,AttributeError):
        lease.unlink(missing_ok=True)
        return False

def resolve_resource_offer(cfg,net,fc,policy_guard):
    """Persist a discovered target offer before authorizing any source debit.

    Never replace it merely on expiry: retained in-transit resources must
    still identify this exact invitation following a worker restart.
    """
    if "resourceOffer" in cfg: return cfg["resourceOffer"]
    import tempfile
    from services import shared_resource_link, shared_identity as keys, shared_transaction as tx
    path=Path(cfg["resourceDiscoverPath"])
    keys.private_dir(path.parent)
    if not policy_guard(): raise ValueError("resource discovery paused")
    try: return frame.read_private(path,shared_resource_link.LIMIT)
    except FileNotFoundError: pass
    offered=shared_resource_link.discover(fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),net,cfg["peerAddress"],cfg["peerPort"])
    if not policy_guard(): raise ValueError("resource discovery policy changed")
    raw=tx.canonical(offered)
    if len(raw)>shared_resource_link.LIMIT: raise ValueError("resource discovery budget")
    fd,tmp=tempfile.mkstemp(prefix=".resource-offer-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        try: os.link(tmp,path)
        except FileExistsError: pass
        settlement.sync_dir(path.parent)
    finally: Path(tmp).unlink(missing_ok=True)
    return frame.read_private(path,shared_resource_link.LIMIT)


def cache_resource_offer(path,offered):
    """Private immutable active invitation; never replace unresolved escrow."""
    import tempfile
    from services import shared_resource_link, shared_identity as keys, shared_transaction as tx
    path=Path(path);keys.private_dir(path.parent)
    raw=tx.canonical(offered)
    if len(raw)>shared_resource_link.LIMIT: raise ValueError("resource discovery budget")
    fd,tmp=tempfile.mkstemp(prefix=".resource-offer-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        try: os.link(tmp,path)
        except FileExistsError: pass
        settlement.sync_dir(path.parent)
    finally: Path(tmp).unlink(missing_ok=True)
    return frame.read_private(path,shared_resource_link.LIMIT)


def retire_resource_offer(path,offered,proof,replacement=None):
    """Archive exact completed offer before unlinking or atomically replacing."""
    from services import shared_resource_link, shared_identity as keys, shared_transaction as tx
    from services.shared_independent_release import atomic_private
    path=Path(path);history=keys.private_dir(path.parent/(path.name+".history"))
    if frame.read_private(path,shared_resource_link.LIMIT)!=offered:
        raise ValueError("resource active offer changed")
    archive=history/(offered["body"]["id"]+".json")
    record={"offer":offered,"proof":proof}
    limit=shared_resource_link.LIMIT*2
    if archive.exists() or archive.is_symlink():
        if frame.read_private(archive,limit)!=record: raise ValueError("resource archive conflict")
    else:
        # Terminal invitation history is immutable; disk capacity, not the
        # active escrow budget, bounds this retained evidence.
        atomic_private(archive,tx.canonical(record))
    if replacement is None:
        path.unlink();settlement.sync_dir(path.parent)
    else:
        atomic_private(path,tx.canonical(replacement))


def resolve_auto_target(master,cfg,net,fc,key,pins,repo,policy_guard,*,new_offer_guard=None):
    from services import shared_resource_link, shared_resource_auto
    path=Path(cfg["resourceAutoTargetPath"])
    if not policy_guard(): raise ValueError("resource auto target paused")
    try: return frame.read_private(path,shared_resource_link.LIMIT)
    except FileNotFoundError: pass
    recovered=recover_receiver_offer(cfg,net,fc,policy_guard,"resource",master=master)
    if recovered is not None: return cache_resource_offer(path,recovered)
    if new_offer_guard is not None and not new_offer_guard(): return None
    inventory=shared_resource_link.fetch_inventory(fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),net,cfg["peerAddress"],cfg["peerPort"])
    offered=shared_resource_auto.select(master,key,pins,repo,inventory,source_index=cfg["resourceSourceIndex"],boundary=bool(cfg.get("resourceBoundary")))
    if offered is None: return None
    if not policy_guard(): raise ValueError("resource auto target policy changed")
    if new_offer_guard is not None and not new_offer_guard(): return None
    return cache_resource_offer(path,offered)


def bootstrap_resource_source(master,cfg,net,fc,repo,policy_guard):
    restored=recover_donor_offer(master,cfg,fc,policy_guard,"resource")
    if restored is not None: return restored
    from services import shared_resource_link
    path=Path(cfg["resourceDiscoverPath"])
    try: return frame.read_private(path,shared_resource_link.LIMIT)
    except FileNotFoundError: pass
    endpoint=shared_resource_link.InventoryEndpoint(master,fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),net,repo,policy_guard)
    endpoint.boundary_source_index=cfg["resourceSourceIndex"] if cfg.get("resourceBoundary") else None
    server=link.Listener(endpoint,cfg["address"],cfg["port"],peer_address=cfg["peerAddress"])
    worker=threading.Thread(target=server.serve,daemon=True);worker.start()
    try:
        deadline=time.monotonic()+25
        while worker.is_alive() and time.monotonic()<deadline and policy_guard():
            try: return resolve_resource_offer(cfg,net,fc,policy_guard)
            except (OSError,EOFError,ValueError,sqlite3.Error): time.sleep(1)
        return None
    finally: server.close();worker.join(7)


def advance_resource_cycle(endpoint,cfg,net,fc,runtime):
    """Rotate only after durable bilateral settlement, cancellation or refund."""
    from services import shared_resource_link, shared_resource_v2 as resource
    if not endpoint.policy_guard() or (runtime/"v2-frame-request.json").exists(): return False
    state=endpoint.state()
    if endpoint.role=="target" and "resourceAutoTargetPath" in cfg:
        if state["phase"]=="credited":
            proof=endpoint.confirm_settled(cfg["peerAddress"],cfg["peerPort"])
        elif state["phase"]=="refused":
            proof=endpoint.confirm_refunded(cfg["peerAddress"],cfg["peerPort"])
        elif state["phase"]=="waiting" and time.time()>=endpoint.offer["expiresAt"]:
            proof=endpoint.confirm_cancelled(cfg["peerAddress"],cfg["peerPort"])
        else: return False
        if not endpoint.policy_guard() or endpoint.state()!=state: return False
        retire_resource_offer(cfg["resourceAutoTargetPath"],endpoint.offered,proof)
        return True
    if endpoint.role=="source" and state["phase"] in ("settled","cancelled","refunded") and cfg.get("resourceCycle"):
        next_offer=shared_resource_link.discover(fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),net,cfg["peerAddress"],cfg["peerPort"])
        b=resource.read_offer(next_offer,endpoint.pins)
        if b["id"]==endpoint.id: return False
        if (not resource.is_automatic(b) or (b.get("autoBoundary") and (not cfg.get("resourceBoundary") or b["sourceIndex"]!=cfg["resourceSourceIndex"]))
                or b["sourceScope"]!=endpoint.offer["sourceScope"]
                or b["targetScope"]!=endpoint.offer["targetScope"]):
            raise ValueError("resource cycle replacement scope")
        if not endpoint.policy_guard() or endpoint.state()!=state: return False
        retire_resource_offer(cfg["resourceDiscoverPath"],endpoint.offered,state["receipt"],next_offer)
        return True
    return False


def run_resource(endpoint,cfg,runtime,net=None,fc=None):
    """Use the same supervisor-owned process and single frame mailbox."""
    from services import shared_resource_link
    stop=threading.Event()
    signal.signal(signal.SIGTERM,lambda *_:stop.set())
    signal.signal(signal.SIGINT,lambda *_:stop.set())
    server=link.Listener(endpoint,cfg["address"],cfg["port"],peer_address=cfg["peerAddress"])
    worker=threading.Thread(target=server.serve,daemon=True)
    worker.start()
    try:
        while not stop.is_set() and worker.is_alive() and endpoint.policy_guard():
            try:
                shared_resource_link.tick(endpoint,cfg["peerAddress"],cfg["peerPort"],runtime)
                if advance_resource_cycle(endpoint,cfg,net,fc,runtime): return
            except (OSError,EOFError,ValueError,sqlite3.Error,TypeError,KeyError,AttributeError):
                (runtime/frame.EXPORT_LEASE).unlink(missing_ok=True)
            stop.wait(2)
    finally:
        (runtime/frame.EXPORT_LEASE).unlink(missing_ok=True)
        server.close();worker.join(7)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--master",type=Path,required=True)
    p.add_argument("--world",type=Path,required=True)
    p.add_argument("--runtime",type=Path,required=True)
    p.add_argument("--frame-config",type=Path,required=True)
    p.add_argument("--delivery-config",type=Path,required=True)
    a=p.parse_args()
    key,pins=frame.context(a.world,a.runtime,a.frame_config)
    fc=frame.read_config(a.frame_config)
    raw=frame.read_private(a.delivery_config,32768)
    if isinstance(raw,dict) and ("residentConfig" in raw or "resourceConfig" in raw or "lanes" in raw):
        from deployment import shared_combined_delivery
        return shared_combined_delivery.run(a,key,pins,fc)
    if "peerCertificate" not in fc or len(pins)!=2:
        raise ValueError("multiple pinned peers require group delivery configuration")
    cfg,net=config(a.delivery_config)
    worlds=Worlds(a.master)
    if worlds.world_root(worlds.context()["worldId"]).resolve()!=a.world.resolve(): raise ValueError("v2 delivery active world")
    opening_scope=worlds.context()
    opening_control=shared_control.read(a.master)
    if opening_control["paused"]: raise ValueError("v2 delivery paused")
    original_cfg=cfg
    def policy_guard():
        return (shared_control.revision_allowed(a.master,opening_control) and shared_control.managed_runtime_allowed(os.environ) and frame.policy_allowed(a.frame_config)
                and worlds.context()==opening_scope and not worlds.transitioning()
                and config(a.delivery_config)[0]==original_cfg and frame.read_config(a.frame_config)==fc)
    if set(cfg)&{"resourceOffer","resourceDiscoverPath","resourceAutoTargetPath"}:
        if os.environ.get("NEONOCEAN_SHARED_RESOURCE_FRAME")!="1":
            raise ValueError("resource delivery frame opt-in required")
        from services import shared_resource_link, shared_resource_v2 as resource
        repo=Path(__file__).resolve().parents[1]
        for name in ("resourceDiscoverPath","resourceAutoTargetPath"):
            if name in cfg and Path(cfg[name]).resolve() in (a.delivery_config.resolve(),a.frame_config.resolve()):
                raise ValueError("resource cache overlaps configuration")
        if "resourceAutoTargetPath" in cfg:
            offered=resolve_auto_target(a.master,cfg,net,fc,key,pins,repo,policy_guard)
        elif cfg.get("resourceCycle"):
            offered=bootstrap_resource_source(a.master,cfg,net,fc,repo,policy_guard)
        else:
            offered=recover_donor_offer(a.master,cfg,fc,policy_guard,"resource") or resolve_resource_offer(cfg,net,fc,policy_guard)
        if offered is None: return
        endpoint=shared_resource_link.Endpoint(a.master,fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),
            offered,net,repo,confirmation=fc["confirmation"],policy_guard=policy_guard)
        if "resourceDiscoverPath" in cfg and endpoint.role!="source":
            raise ValueError("resource discovery donor role")
        if "resourceAutoTargetPath" in cfg and (endpoint.role!="target" or not resource.is_automatic(endpoint.offer)):
            raise ValueError("resource auto target role")
        if cfg.get("resourceCycle") and not resource.is_automatic(endpoint.offer):
            raise ValueError("resource cycle requires automatic offer")
        if endpoint.offer.get("autoBoundary") and (not cfg.get("resourceBoundary") or endpoint.offer["sourceIndex"]!=cfg.get("resourceSourceIndex")):
            raise ValueError("resource boundary offer not authorized by local topology")
        endpoint.boundary_source_index=cfg["resourceSourceIndex"] if cfg.get("resourceBoundary") and endpoint.role=="source" else None
        if endpoint.key!=key or endpoint.pins!=pins or endpoint.scope!=opening_scope:
            raise ValueError("resource delivery frame binding")
        if cfg.get("resourceRefuseExpired") and endpoint.role!="target":
            raise ValueError("resource refusal policy requires target role")
        endpoint.refuse_expired=bool(cfg.get("resourceRefuseExpired"))
        endpoint.publish_inventory=bool(cfg.get("resourceCycle"))
        return run_resource(endpoint,cfg,a.runtime,net,fc)
    if "discoverOfferPath" in cfg and Path(cfg["discoverOfferPath"]).resolve() in (a.delivery_config.resolve(),a.frame_config.resolve()):
        raise ValueError("v2 discovery cache overlaps configuration")
    repo=Path(__file__).resolve().parents[1]
    if "selectedBundlePath" in cfg:
        path=Path(cfg["selectedBundlePath"]).resolve()
        reserved=[a.delivery_config.resolve(),a.frame_config.resolve()]
        if "selectSourceSnapshotPath" in cfg: reserved.append(Path(cfg["selectSourceSnapshotPath"]).resolve())
        if path in reserved:
            raise ValueError("v2 selection cache overlaps configuration")
        source_fetch=(lambda:link.fetch_source_snapshot(fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),net,cfg["peerAddress"],cfg["peerPort"],allow_forwards=bool(cfg.get("forwardOffers")),return_hints=bool(cfg.get("forwardOffers") and cfg.get("returnOffers")),revisit_hints=bool(cfg.get("forwardOffers") and cfg.get("returnOffers")))) if cfg.get("fetchSourceSnapshot") else None
        recovered=recover_receiver_offer(cfg,net,fc,policy_guard,"resident",master=a.master)
        if recovered is not None:
            cfg={**cfg,"offer":recovered,"_recoveredCommittedOffer":True}
        else:
            selected=resolve_selected_bundle(a.master,cfg,key,pins,repo,fc["confirmation"],policy_guard,source_fetch=source_fetch)
            cfg={**cfg,"offer":selected["offer"]}
    else:
        cfg={**cfg,"offer":resolve_bootstrap_offer(a.master,cfg,net,fc,policy_guard)}
    e=link.Endpoint(a.master,fc["identityRoot"],tls.Trust([fc["peerCertificate"]]),cfg["offer"],net,Path(__file__).resolve().parents[1],confirmation=fc["confirmation"])
    e.policy_guard=policy_guard
    e.publish_source_snapshot=bool(cfg.get("publishSourceSnapshot"))
    e.publish_forward_candidates=bool(cfg.get("allowForwardHandoff"))
    if e.key!=key or e.pins!=pins: raise ValueError("v2 delivery frame owner binding")
    if cfg.get("publishTargetSnapshot") and not cfg.get("_recoveredCommittedOffer"):
        if e.role!="target": raise ValueError("v2 snapshot publisher role")
        def approved_bundle():
            if config(a.delivery_config)[0]!=original_cfg: raise ValueError("v2 snapshot configuration changed")
            if "selectedBundlePath" in cfg:
                return frame.read_private(Path(cfg["selectedBundlePath"]),link.OFFER_BUNDLE_LIMIT)
            return {"offer":cfg["offer"],"targetSnapshot":frame.read_private(Path(cfg["targetSnapshotPath"]),frame.REQUEST_LIMIT)}
        e.bundle_provider=approved_bundle
    if cfg.get("fetchTargetSnapshot") and e.role!="source": raise ValueError("v2 snapshot fetcher role")
    if cfg.get("refundRefused") and e.role!="source": raise ValueError("v2 refund policy role")
    if cfg.get("refuseExpiredEscrow") and e.role!="target": raise ValueError("v2 refusal policy role")
    stop=threading.Event()
    signal.signal(signal.SIGTERM,lambda *_:stop.set())
    signal.signal(signal.SIGINT,lambda *_:stop.set())
    server=None;worker=None
    try:
        while not stop.is_set():
            if not e.policy_guard(): return
            if config(a.delivery_config)[0]!=original_cfg or frame.read_config(a.frame_config)!=fc or worlds.context()!=e.scope or worlds.world_root(worlds.context()["worldId"]).resolve()!=a.world.resolve() or worlds.transitioning(): return
            if server is None or not worker.is_alive():
                if server is not None: server.close();worker.join(7)
                server=None
                try:
                    server=link.Listener(e,cfg["address"],cfg["port"],peer_address=cfg["peerAddress"])
                    worker=threading.Thread(target=server.serve,daemon=True);worker.start()
                except OSError: pass
            if delivery_step(e,cfg,net,fc,a.runtime,worlds):
                return
            stop.wait(2)
    finally:
        (a.runtime/frame.EXPORT_LEASE).unlink(missing_ok=True)
        if server is not None: server.close();worker.join(7)

if __name__=="__main__": main()
