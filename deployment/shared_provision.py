"""Derive existing V2 lanes from one owner-approved linear LAN roster.

No enrollment, certificate approval, remote writes or change to an existing
world. The supervisor calls this only while holding the local engine lock.
Both peers use the same ordered roster and base port. Version 1 retains
the original unidirectional arrangement; version 2 adds reverse lanes.
Version 3 derives a deterministic logical order from approved identities,
without any configured remote address. No physical screen order is inferred.
Dynamic authenticated addresses are required before a lane can start.
"""
import os
import hashlib
from pathlib import Path
from services import shared_auto, shared_identity as keys, shared_tls as tls
from services import shared_v2_frame as frame, shared_v2_store as v2
from services import shared_control as control, shared_contract as wire
from services import shared_settlement as settlement, shared_transaction as tx
from services.shared_independent_release import atomic_private
from services.worlds import Worlds
from services.world_store import WorldStore


def immutable(path,value,limit=32768):
    raw=tx.canonical(value)
    if len(raw)>limit: raise ValueError("shared provision file budget")
    # Called under the engine lock. Never overwrite a previously retained
    # lane or its caches when a manifest changes.
    if path.exists() or path.is_symlink():
        if frame.read_private(path,limit)!=value:
            raise ValueError("shared provision configuration changed")
    else:
        atomic_private(path,raw)


AUTO_PORT=5100


class RetirementPending(ValueError):
    """An exact old-lane debit still requires its terminal evidence."""


def automatic_manifest(owner,trust):
    """Reserve all approved pairs; actual new-debit adjacency follows
    the fresh mutually observed component, not the offline roster."""
    identities=sorted({owner,*trust.pins})
    return {"version":4,"basePort":AUTO_PORT,"members":identities}


def plan(manifest,policy,network,owner,trust,root):
    if (not isinstance(manifest,dict) or set(manifest)!={"version","basePort","members"}
            or type(manifest["version"]) is not int or manifest["version"] not in (1,2,3,4)
            or type(manifest["basePort"]) is not int or not isinstance(manifest["members"],list)
            or not 2<=len(manifest["members"])<=wire.MAX_PEERS+1):
        raise ValueError("shared provision roster")
    rows=manifest["members"];base=manifest["basePort"]
    mesh=manifest["version"]==4
    dynamic_only=manifest["version"] in (3,4)
    width=4 if manifest["version"]>=2 else 2
    edge_count=len(rows)*(len(rows)-1)//2 if mesh else len(rows)-1
    if not 1024<=base<=65535-width*edge_count+1:
        raise ValueError("shared provision port range")
    identities=[];addresses=[]
    if dynamic_only:
        if any(not wire.hex64(row) for row in rows) or rows!=sorted(rows):
            raise ValueError("shared provision canonical identity order")
        identities=list(rows)
        addresses=[policy["address"] if identity==owner else None for identity in rows]
    else:
        for row in rows:
            if not isinstance(row,dict) or set(row)!={"peer","address"} or not wire.hex64(row["peer"]):
                raise ValueError("shared provision member")
            identities.append(row["peer"])
            addresses.append(shared_auto.peer.private_endpoint(row["address"],network))
    if len(set(identities))!=len(rows) or (not dynamic_only and len(set(addresses))!=len(rows)) or set(identities)!={owner,*trust.pins}:
        raise ValueError("shared provision trust roster")
    index=identities.index(owner)
    shared_auto.peer.private_endpoint(policy["address"],network)
    if addresses[index]!=policy["address"] or policy["port"] in range(base,base+width*edge_count):
        raise ValueError("shared provision local address or port overlap")
    result=[]
    for other in (range(len(rows)) if mesh else (index-1,index+1)):
        if not 0<=other<len(rows) or other==index: continue
        peer=identities[other];lo,hi=sorted((index,other));left=index==lo
        # Each unordered pair gets a distinct four-port block. Appending
        # a larger identity preserves prior pair ports; roster reordering
        # uses a new immutable generation, not a new escrow namespace.
        edge=hi*(hi-1)//2+lo if mesh else lo
        prefix=root/peer
        common={"version":2,"network":str(network),"address":addresses[index],"peerAddress":addresses[other]}
        resident={**common,"port":base+width*edge,"peerPort":base+width*edge}
        resource={**common,"port":base+width*edge+1,"peerPort":base+width*edge+1}
        if left:
            resident.update(discoverOfferPath=str(prefix/"resident-offer.json"),fetchTargetSnapshot=True,
                publishSourceSnapshot=True,cycleOffers=True,refundRefused=True,
                allowBreedingHandoff=True,allowForwardHandoff=True)
            resource.update(resourceAutoTargetPath=str(prefix/"resource-offer.json"),
                            resourceSourceIndex=1,resourceBoundary=True)
        else:
            resident.update(selectedBundlePath=str(prefix/"resident-bundle.json"),fetchSourceSnapshot=True,
                publishTargetSnapshot=True,cycleOffers=True,entrySide="left",ecologyCycle=True,
                forwardOffers=True,refuseExpiredEscrow=True)
            resource.update(resourceDiscoverPath=str(prefix/"resource-offer.json"),
                            resourceCycle=True,resourceSourceIndex=1,resourceBoundary=True)
        result.append((peer,resident,resource))
        if manifest["version"]>=2:
            # Separate durable caches and ports for the reverse direction.
            # Seam index describes the donor's actual facing boundary.
            reverse_resident={**common,"port":base+width*edge+2,"peerPort":base+width*edge+2}
            reverse_resource={**common,"port":base+width*edge+3,"peerPort":base+width*edge+3}
            if left:
                reverse_resident.update(selectedBundlePath=str(prefix/"resident-reverse-bundle.json"),
                    fetchSourceSnapshot=True,publishTargetSnapshot=True,cycleOffers=True,entrySide="right",
                    ecologyCycle=True,returnOffers=True,forwardOffers=True,refuseExpiredEscrow=True)
                reverse_resource.update(resourceDiscoverPath=str(prefix/"resource-reverse-offer.json"),
                    resourceCycle=True,resourceSourceIndex=0,resourceBoundary=True)
                resident["allowForwardHandoff"]=True
                resource["resourceRefuseExpired"]=True
            else:
                reverse_resident.update(discoverOfferPath=str(prefix/"resident-reverse-offer.json"),
                    fetchTargetSnapshot=True,publishSourceSnapshot=True,cycleOffers=True,
                    refundRefused=True,allowBreedingHandoff=True,allowForwardHandoff=True)
                reverse_resource.update(resourceAutoTargetPath=str(prefix/"resource-reverse-offer.json"),
                    resourceSourceIndex=0,resourceBoundary=True,resourceRefuseExpired=True)
                resident["returnOffers"]=True
            result.append((peer,reverse_resident,reverse_resource))
    return result


def generation_binding(root,manifest,scope,owner,policy,identity_root,*,membership_epoch=None):
    """Immutable generation identity; never use it as an escrow namespace."""
    body={"version":2,"manifest":manifest,"scope":scope,"owner":owner,
          "policyDigest":hashlib.sha256(tx.canonical(policy)).hexdigest(),
          "identityRoot":str(identity_root)}
    if manifest["version"]==4:
        body["meshProtocol"]=wire.mesh_digest(wire.roster_digest(manifest["members"]),manifest["basePort"])
    if membership_epoch is not None:
        if manifest["version"]!=4 or not wire.hex64(membership_epoch): raise ValueError("shared provision membership epoch")
        body["membershipEpoch"]=membership_epoch
    return body,hashlib.sha256(tx.canonical(body)).hexdigest()


class MembershipPending(ValueError):
    """Approved policy is awaiting a matching durable membership epoch."""


def membership_epoch(env,base,policy):
    """Supervisor readiness probe; never initializes membership."""
    from services import shared_membership
    if not policy["enabled"]: return None
    identity_root=Path(env.get("NEONOCEAN_SHARED_ROOT",str(Path(base)/"shared-identity"))).resolve()
    try:
        key,owner,_=keys.device(identity_root)
        trust=tls.Trust(policy["certificates"])
        return shared_membership.require(key.parent,owner,{owner,*trust.pins})["epoch"]
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return None


def publish_generation(root,scope,owner,generation,policy,policy_path,master,key,approved,epoch,worlds,world_scope):
    """Lock order matches frame commits and membership reconciliation."""
    from services import shared_membership, shared_term_journal
    with control.transaction_admission(master,policy_path) as admitted:
        if not admitted: raise MembershipPending("shared provision owner admission")
        with shared_term_journal.admission(key.parent) as held:
            if not held: raise MembershipPending("shared provision term admission")
            if (worlds.transitioning() or worlds.context()!=world_scope
                    or shared_auto.read_policy(Path(policy_path))[0]!=policy):
                raise MembershipPending("shared provision activation changed")
            try: current=shared_membership.require(key.parent,owner,approved)["epoch"]
            except (OSError,ValueError): raise MembershipPending("shared provision membership changed")
            if current!=epoch: raise MembershipPending("shared provision membership changed")
            atomic_private(root/"active-generation.json",tx.canonical({"version":1,"generation":generation,
                                "scope":scope,"owner":owner}))


def prior_frame(root,scope,owner):
    marker=root/"active-generation.json"
    if marker.exists() or marker.is_symlink():
        value=frame.read_private(marker,32768)
        if (not isinstance(value,dict) or set(value)!={"version","generation","scope","owner"}
                or type(value["version"]) is not int or value["version"]!=1
                or value["scope"]!=scope or value["owner"]!=owner or not wire.hex64(value["generation"])):
            raise ValueError("shared provision active generation")
        directory=root/"generations"/value["generation"]
        binding=frame.read_private(directory/"binding.json",32768)
        if (hashlib.sha256(tx.canonical(binding)).hexdigest()!=value["generation"]
                or binding["scope"]!=scope or binding["owner"]!=owner):
            raise ValueError("shared provision generation binding")
        return frame.read_config(directory/"frame.json")
    legacy=root/"frame.json"
    if legacy.exists() or legacy.is_symlink():
        return frame.read_config(legacy)
    return None


def require_retiring_lanes_settled(root,world,scope,key,old_fc,new_peers):
    """A removed lane may not strand an unresolved local debit.

    Historical keys are used only to verify terminal evidence, never to
    authorize a new connection. Incoming unknown remote debits cannot be
    inferred or refunded here; their original evidence remains retained.
    """
    if old_fc is None: return
    from services import shared_resource_journal as resource
    from services.shared_v2_link import verify_receipt
    import json
    trust=tls.Trust(frame.certificates(old_fc))
    retired=set(trust.pins)-set(new_peers)
    if not retired: return
    store=WorldStore(world,readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,scope,key)
        owner=auth["owner"]
        if old_fc["worldRoot"]!=str(Path(world).resolve()):
            raise ValueError("shared provision previous world")
        # Unresolved rows remain in the active journal by design.
        for id,kind,raw in store.db.execute("SELECT id,kind,payload FROM "+v2.TABLE+" WHERE kind IN ('export','resource_debit')"):
            event=json.loads(raw)
            if kind=="resource_debit":
                body,_,historical=resource.verify(event)
                if body["target"] not in retired: continue
                resource.bind_owner(event,body,historical,auth)
                if historical.get(body["target"])!=bytes.fromhex(trust.pins[body["target"]]):
                    raise ValueError("shared provision retired resource pin")
                if resource.existing(store.db,"resource_settle",body["id"]) is None and resource.existing(store.db,"resource_refund",body["id"]) is None:
                    raise RetirementPending("shared provision retiring resource escrow pending")
            else:
                capsule=event["capsule"]
                remote=capsule["body"]["offer"]["body"]["target"]
                if remote not in retired: continue
                from services import shared_v2_capsule as cap
                pins={owner:bytes.fromhex(auth["public"]),remote:bytes.fromhex(trust.pins[remote])}
                body,offer=cap.read_capsule(capsule,pins)
                if body["sourceScope"]!=auth["scope"] or offer["source"]!=owner:
                    raise ValueError("shared provision retired resident scope")
                refund=v2.existing(store.db,v2.refund_id(capsule),"refund")
                if refund is not None:
                    cap.verify_refusal(capsule,v2.verify_terminal_event(refund),pins)
                else:
                    try: receipt=settlement.private_read(v2.directory(world)/("v2-delivery-"+id+".json"))
                    except FileNotFoundError as exc: raise RetirementPending("shared provision retiring resident escrow pending") from exc
                    verify_receipt(receipt,capsule,offer,pins)
    finally: store.close()


def recovery_only(env,base,world):
    """Keep the local terminal frame available while generation is blocked.

    No delivery worker, no new transfer authority, no active generation
    replacement. Only still-approved old pins are admitted.
    """
    if not control.managed_runtime_allowed(env) or env.get("NEONOCEAN_SHARED_OBSERVATION")=="0": return False
    policy,_,_=shared_auto.read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))
    if not policy["enabled"]: return False
    identity_root=Path(env.get("NEONOCEAN_SHARED_ROOT",str(Path(base)/"shared-identity"))).resolve()
    key,owner,_=keys.device(identity_root)
    worlds=Worlds(env["NEONOCEAN_WORLD_MASTER"]);scope=worlds.context()
    if worlds.transitioning() or worlds.world_root(scope["worldId"]).resolve()!=Path(world).resolve(): return False
    store=WorldStore(world,readonly=True)
    try:
        store.db.execute("BEGIN")
        enrolled=v2.owner_scope(store,scope,key)
    finally: store.close()
    root=Path(world).resolve()/".shared-provision-v1"
    prior=prior_frame(root,enrolled["scope"],owner)
    if prior is None: return False
    certs=sorted(set(frame.certificates(prior))&set(policy["certificates"]))
    if not certs: return False
    cfg={"version":2,"confirmation":v2.CONFIRM,"identityRoot":str(identity_root),
         "worldRoot":str(Path(world).resolve()),"peerCertificates":certs}
    from services.shared_v2_capsule import hash_value
    directory=keys.private_dir(keys.private_dir(root/"generations")/("recovery-"+hash_value(cfg)))
    path=directory/"frame.json"
    immutable(path,cfg)
    if worlds.transitioning() or worlds.context()!=scope or shared_auto.read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))[0]!=policy:
        return False
    env.update(NEONOCEAN_SHARED_V2_FRAME_CONFIG=str(path),NEONOCEAN_SHARED_V2_FRAME="1",
               NEONOCEAN_SHARED_RESOURCE_FRAME="1",NEONOCEAN_SHARED_TERMINAL_ONLY="1")
    return True


def retirement_ready(env,base,world):
    """Read-only retry check for a previously blocked automatic generation.

    Never writes configs, changes the active generation, or restarts a
    healthy engine merely because a remote terminal receipt is missing.
    The final stopped-engine provisioning path repeats every check.
    """
    if (not control.managed_runtime_allowed(env) or not control.allowed(env["NEONOCEAN_WORLD_MASTER"])
            or env.get("NEONOCEAN_SHARED_OBSERVATION")=="0"):
        return False
    policy,_,network=shared_auto.read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))
    if not policy["enabled"]: return False
    identity_root=Path(env.get("NEONOCEAN_SHARED_ROOT",str(Path(base)/"shared-identity"))).resolve()
    key,owner,_=keys.device(identity_root)
    trust=tls.Trust(policy["certificates"])
    root=Path(world).resolve()/".shared-provision-v1"
    worlds=Worlds(env["NEONOCEAN_WORLD_MASTER"]);scope=worlds.context()
    if worlds.transitioning() or worlds.world_root(scope["worldId"]).resolve()!=Path(world).resolve():
        return False
    store=WorldStore(world,readonly=True)
    try:
        store.db.execute("BEGIN")
        enrolled=v2.owner_scope(store,scope,key)
    finally: store.close()
    lanes=plan(automatic_manifest(owner,trust),policy,network,owner,trust,root)
    old_fc=prior_frame(root,enrolled["scope"],owner)
    if old_fc is None: return False
    try:
        require_retiring_lanes_settled(root,world,scope,key,old_fc,{peer for peer,_,_ in lanes})
    except RetirementPending:
        return False
    return (not worlds.transitioning() and worlds.context()==scope
            and shared_auto.read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))[0]==policy)


def configure(env,base,world,authority):
    """Return false when unconfigured. Refuse partial/manual config overlap."""
    name="NEONOCEAN_SHARED_TOPOLOGY"
    explicit=bool(env.get(name))
    if not explicit and env.get("NEONOCEAN_SHARED_AUTO_TOPOLOGY","1")!="1": return False
    if (not control.managed_runtime_allowed(env) or env.get("NEONOCEAN_SHARED_OBSERVATION")=="0"
            or not authority or authority.get("kind")!="resident_escrow_v2"):
        return False
    if any(env.get(k) for k in ("NEONOCEAN_SHARED_V2_FRAME_CONFIG","NEONOCEAN_SHARED_V2_DELIVERY_CONFIG")):
        if explicit: raise ValueError("shared provision manual configuration overlap")
        return False
    if not env.get("NEONOCEAN_SHARED_POLICY") or not env.get("NEONOCEAN_WORLD_MASTER"):
        if explicit: raise ValueError("shared provision needs existing trust policy")
        return False
    root=Path(world).resolve()/".shared-provision-v1"
    if explicit:
        path=Path(env[name])
        if not path.is_absolute(): raise ValueError("shared provision topology path")
        manifest=frame.read_private(path,32768)
    else:
        # Never silently reinterpret an existing manually ordered world.
        binding=root/"binding.json"
        if binding.exists() or binding.is_symlink():
            retained=frame.read_private(binding,32768)
            if retained["manifest"]["version"] not in (3,4):
                return False
        manifest=None
    policy,_,network=shared_auto.read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))
    if not policy["enabled"]: return False
    identity_root=Path(env.get("NEONOCEAN_SHARED_ROOT",str(Path(base)/"shared-identity"))).resolve()
    key,owner,pub=keys.device(identity_root)
    trust=tls.Trust(policy["certificates"])
    if manifest is None: manifest=automatic_manifest(owner,trust)
    epoch=None
    if not explicit:
        from services import shared_membership
        try: epoch=shared_membership.active_epoch(key.parent,owner,{owner,*trust.pins})
        except (OSError,ValueError) as exc: raise MembershipPending("shared provision membership pending") from exc
    worlds=Worlds(env["NEONOCEAN_WORLD_MASTER"]);scope=worlds.context()
    if worlds.transitioning() or worlds.world_root(scope["worldId"]).resolve()!=Path(world).resolve():
        raise ValueError("shared provision active world")
    store=WorldStore(world,readonly=True)
    try:
        store.db.execute("BEGIN")
        enrolled=v2.owner_scope(store,scope,key)
    finally: store.close()
    lanes=plan(manifest,policy,network,owner,trust,root)
    keys.private_dir(root)
    base_binding={"manifest":manifest,"scope":enrolled["scope"],"owner":owner}
    marker=root/"binding.json"
    if explicit:
        immutable(marker,base_binding)
        config_root=root
    else:
        if marker.exists() or marker.is_symlink():
            retained=frame.read_private(marker,32768)
            if set(retained)!={"manifest","scope","owner"} or retained["manifest"]["version"] not in (3,4) or retained["scope"]!=enrolled["scope"] or retained["owner"]!=owner:
                raise ValueError("shared provision retained enrollment")
        else: immutable(marker,base_binding)
        old_fc=prior_frame(root,enrolled["scope"],owner)
        require_retiring_lanes_settled(root,world,scope,key,old_fc,{peer for peer,_,_ in lanes})
        binding,generation=generation_binding(root,manifest,enrolled["scope"],owner,policy,identity_root,membership_epoch=epoch)
        generations=keys.private_dir(root/"generations")
        config_root=keys.private_dir(generations/generation)
        immutable(config_root/"binding.json",binding)
    pins={owner:pub}
    certs=[]
    rows=[]
    from deployment import shared_combined_delivery as combined
    bidirectional=manifest["version"]>=2
    for peer,resident,resource in lanes:
        # Cache namespace stays exactly the same across topology versions.
        keys.private_dir(root/peer)
        directory=keys.private_dir(config_root/peer)
        pem=trust.certificates[peer][1]
        if peer not in pins:
            certs.append(pem);pins[peer]=bytes.fromhex(trust.pins[peer])
        for kind,cfg in (("resident",resident),("resource",resource)):
            direction=combined.lane_direction(cfg,kind)
            location=directory/(kind+("-"+direction if bidirectional else "")+".json")
            immutable(location,cfg,settlement.MAX_BYTES)
            row={"peer":peer,"kind":kind,"config":str(location)}
            if bidirectional: row["direction"]=direction
            rows.append(row)
    fc={"version":2,"confirmation":v2.CONFIRM,"identityRoot":str(identity_root),
        "worldRoot":str(Path(world).resolve()),"peerCertificates":certs}
    fp=config_root/"frame.json";dp=config_root/"delivery.json"
    immutable(fp,fc)
    delivery_config={"version":3 if bidirectional else 2,"lanes":rows,"dynamicPeerAddresses":True}
    if not explicit:
        delivery_config["topologyRoster"]=wire.roster_digest(manifest["members"])
        delivery_config["topologyMesh"]=wire.mesh_digest(delivery_config["topologyRoster"],manifest["basePort"])
    immutable(dp,delivery_config)
    combined.group_configurations(dp,fp,frame.read_config(fp),pins)
    if worlds.transitioning() or worlds.context()!=scope or shared_auto.read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))[0]!=policy:
        raise ValueError("shared provision authority changed")
    if explicit and frame.read_private(path,32768)!=manifest:
        raise ValueError("shared provision manifest changed")
    if not explicit:
        # Publish only after full configuration and policy/scope validation.
        # Previous generation remains immutable for auditing/recovery.
        publish_generation(root,enrolled["scope"],owner,generation,policy,env["NEONOCEAN_SHARED_POLICY"],
                           env["NEONOCEAN_WORLD_MASTER"],key,{owner,*trust.pins},epoch,worlds,scope)
        env["NEONOCEAN_SHARED_MEMBERSHIP_EPOCH"]=epoch
    env.update(NEONOCEAN_SHARED_V2_FRAME_CONFIG=str(fp),NEONOCEAN_SHARED_V2_DELIVERY_CONFIG=str(dp),
               NEONOCEAN_SHARED_RESOURCE_FRAME="1")
    return True
