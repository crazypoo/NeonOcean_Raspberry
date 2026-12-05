"""Local owner mailbox for V2 frame-boundary transactions.

The Godot main thread drains its save worker and flushes the current state,
prepares a detached native-compatible candidate, then asks this helper to
commit exactly that candidate. No network entry, no remote request writer.
Only explicit disposable enrolled foreground sessions are supported.
"""
import argparse
import hashlib
import json
import math
import os
import stat
import time
import tempfile
from pathlib import Path
from . import shared_v2_store as v2, shared_v2_capsule as cap
from . import shared_identity as keys, shared_tls as tls, shared_transaction as tx
from . import shared_settlement as settlement
from .shared_independent_release import atomic_private
from .world_store import WorldStore, MAX_BYTES, validate

REQUEST_LIMIT=MAX_BYTES+cap.LIMIT+16384
PLAN_LIMIT=MAX_BYTES+cap.LIMIT*2+32768

def read_private(path,limit):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>limit:
            raise ValueError("v2 frame file permissions or budget")
        raw=f.read(limit+1)
    value=json.loads(raw)
    if len(raw)>limit or raw!=tx.canonical(value): raise ValueError("v2 frame canonical file")
    return value

def enqueue(runtime,request):
    """Single-slot atomic no-overwrite publication by the local owner worker.

    The frame owns removal; multiple producers cannot overwrite a pending
    command. A source may retain a committed capsule indefinitely if busy.
    """
    runtime=keys.private_dir(runtime)
    raw=tx.canonical(request)
    if len(raw)>REQUEST_LIMIT: raise ValueError("v2 frame request budget")
    fd,temp=tempfile.mkstemp(prefix=".v2-frame-",dir=runtime)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        try: os.link(temp,runtime/"v2-frame-request.json")
        except FileExistsError: return False
        settlement.sync_dir(runtime)
        return True
    finally: Path(temp).unlink(missing_ok=True)

def certificates(cfg):
    base={"version","confirmation","identityRoot","worldRoot"}
    if not isinstance(cfg,dict) or set(cfg) not in (base|{"peerCertificate"},base|{"peerCertificates"}):
        raise ValueError("v2 frame config schema")
    values=[cfg["peerCertificate"]] if "peerCertificate" in cfg else cfg["peerCertificates"]
    from .shared_contract import MAX_PEERS
    if (not isinstance(values,list) or not 1<=len(values)<=MAX_PEERS
            or any(not isinstance(pem,str) or not 1<=len(pem)<=8192 for pem in values)
            or len(set(values))!=len(values)):
        raise ValueError("v2 frame certificate capacity")
    return values


def read_config(path):
    cfg=read_private(Path(path),32768)
    certificates(cfg)
    if (type(cfg["version"]) is not int or cfg["version"]!=2
            or not isinstance(cfg["worldRoot"],str) or not Path(cfg["worldRoot"]).is_absolute()
            or not isinstance(cfg["identityRoot"],str) or not Path(cfg["identityRoot"]).is_absolute()):
        raise ValueError("v2 frame config schema")
    v2.confirm(cfg["confirmation"])
    return cfg


def request_offer(request):
    """Extract the untrusted signed offer for *routing only*.

    The selected bilateral keys are subsequently used to verify the entire
    offer, capsule/debit and terminal proof. No field here grants authority.
    """
    if not isinstance(request,dict): raise ValueError("v2 frame request")
    kind=request.get("kind")
    if kind=="contact_attempt": return request["offer"]
    if kind=="cooperative_counter_confirmation": return request["ack"]["attempt"]["body"]["offer"]
    if kind in ("contact_result","contact_ack"): return request["attempt"]["body"]["offer"]
    if kind in ("export","cancel_expired","resource_debit","resource_cancel"):
        return request["offer"]
    if kind in ("import","refuse","refund"):
        return request["capsule"]["body"]["offer"]
    if kind in ("resource_credit","resource_refuse","resource_refund","resource_settle"):
        return request["debit"]["body"]["offer"]
    raise ValueError("v2 frame request kind")


def bilateral_pins(request,key,pins):
    from .shared_contract import identity,hex64
    owner=identity(keys.public_key(key))
    b=request_offer(request)["body"]
    source,target=b["source"],b["target"]
    if not hex64(source) or not hex64(target) or source==target or owner not in (source,target):
        raise ValueError("v2 frame bilateral owner")
    remote=target if source==owner else source
    if owner not in pins or remote not in pins or pins[owner]!=keys.public_key(key):
        raise ValueError("v2 frame peer not pinned")
    return {owner:pins[owner],remote:pins[remote]}


def request_pins(request,key,pins):
    from . import shared_group_decision as decision
    if request.get("kind")==decision.COOPERATIVE_ACTIONS_KIND:
        if os.environ.get("NEONOCEAN_SHARED_COOPERATIVE_ACTIONS")!="1":
            raise ValueError("cooperative execution not enabled")
        if set(request)!={"kind","certificate","actions"}:
            raise ValueError("cooperative actions frame shape")
        plan=decision.verify_plan_event(request["certificate"],approved_pins=pins)
        if wire_owner(key)!=plan["target"]["owner"]:
            raise ValueError("cooperative actions coordinator")
        return pins
    if request.get("kind")!=decision.COOPERATIVE_KIND:
        bilateral=bilateral_pins(request,key,pins)
        if request.get("kind")=="contact_attempt" and request["offer"]["body"].get("version")==7:
            if os.environ.get("NEONOCEAN_SHARED_COOPERATIVE_ACTIONS")!="1":
                raise ValueError("cooperative action execution not enabled")
            plan=decision.verify_plan_event(request["offer"]["body"]["certificate"],approved_pins=pins)
            if cooperative_round(Path(key).parent,wire_owner(key),pins)!=plan["round"]:
                raise ValueError("cooperative source action topology changed")
            return pins
        return bilateral
    if set(request)!={"kind","plan","votes"}:
        raise ValueError("cooperative frame request shape")
    plan=request["plan"];scopes=decision.validate_plan(plan)
    owner=wire_owner(key)
    if (owner!=plan["target"]["owner"] or not set(scopes)<=set(pins)
            or pins.get(owner)!=keys.public_key(key) or not isinstance(request["votes"],dict)
            or set(request["votes"])!=set(scopes)-{owner}):
        raise ValueError("cooperative frame owner or certificate incomplete")
    return pins


def wire_owner(key):
    from .shared_contract import identity
    return identity(keys.public_key(key))


def cooperative_round(identity_root,owner,pins):
    from . import shared_term_journal as journal, shared_group_view as view
    if identity_root is None: raise ValueError("cooperative identity root unavailable")
    record=journal.read(identity_root,owner,pins)
    if (record is None or "membershipEpoch" not in record
            or not journal.active_hold(identity_root,owner,record)
            or not journal.activated(identity_root,owner,pins,record["membershipEpoch"])):
        raise ValueError("cooperative live term unavailable")
    return view.round_id(record)


def context(root,runtime,config):
    from .shared_control import managed_runtime_allowed
    if os.environ.get("NEONOCEAN_SHARED_V2_FRAME")!="1" or not managed_runtime_allowed(os.environ):
        raise ValueError("v2 frame runtime admission required")
    if str(Path(os.environ["NEONOCEAN_RUNTIME_DIR"]).resolve())!=str(runtime.resolve()):
        raise ValueError("v2 frame runtime binding")
    keys.private_dir(runtime)
    if Path(os.environ["NEONOCEAN_SHARED_V2_FRAME_CONFIG"]).resolve()!=config.resolve():
        raise ValueError("v2 frame config binding")
    cfg=read_config(config)
    if str(root.resolve())!=cfg["worldRoot"]:
        raise ValueError("v2 frame config world")
    key,owner,pub=keys.device(cfg["identityRoot"])
    trust=tls.Trust(certificates(cfg))
    if owner in trust.pins: raise ValueError("v2 frame self peer")
    return key,{owner:pub,**{k:bytes.fromhex(v) for k,v in trust.pins.items()}}

def prepare(store,request,key,pins,repo,base,now):
    enrollment=v2.guard(store.root,store.db)
    if enrollment["public"]!=keys.public_key(key).hex(): raise ValueError("v2 frame owner")
    current=store.load()
    if current["snapshotId"]!=base or current["headSnapshotId"]!=base or current["recovered"]:
        raise ValueError("v2 frame head changed")
    if not isinstance(request,dict): raise ValueError("v2 frame request")
    pins=request_pins(request,key,pins)
    kind=request.get("kind")
    cooperative_ack=(kind=="contact_ack" and request.get("attempt",{}).get("body",{}).get("offer",{}).get("body",{}).get("version")==7)
    if os.environ.get("NEONOCEAN_SHARED_TERMINAL_ONLY")=="1" and kind not in ("resource_settle","resource_refund","cooperative_counter_confirmation") and not cooperative_ack:
        raise ValueError("v2 terminal-only frame cannot initiate or accept a new transfer")
    from . import shared_resource_journal as resource, shared_contact as contact
    if kind=="cooperative_counter_confirmation":
        from . import shared_capture_receipt as execution
        if set(request)!={"kind","ack"}: raise ValueError("counter confirmation request")
        event=execution.counter_confirmation_event(request["ack"])
        execution.verify_counter_confirmation(store.db,event,enrollment,pins)
        prior=v2.existing(store.db,event["id"],kind)
        if prior is not None:
            if prior!=event: raise ValueError("counter confirmation replay conflict")
            return None,prior
        v2.validate_save(store.db,current["data"],event,now=now)
        return current["data"],event
    if kind=="cooperative_actions":
        from . import shared_group_decision as decision
        event=decision.actions_event(request["certificate"],request["actions"],pins)
        prior=v2.existing(store.db,event["id"],kind)
        if prior is not None:
            if prior!=event: raise ValueError("cooperative action replay conflict")
            decision.verify_actions_event(prior,enrollment,pins)
            return None,prior
        if cooperative_round(Path(key).parent,enrollment["owner"],pins)!=event["plan"]["round"]:
            raise ValueError("cooperative actions topology changed")
        activation=v2.target_activation(control_master(store.root))
        for proof in event["actions"].values():
            _,offer=contact.read_attempt(proof,pins)
            if offer["targetActivation"]!=activation:
                raise ValueError("cooperative action target activation changed")
            contact.local_descriptor(current,repo,offer,now)
        after=decision.actions_candidate(current["data"],event)
        v2.validate_save(store.db,after,event,now=now)
        return after,event
    if kind=="cooperative_plan":
        from . import shared_group_decision as decision
        plan=request["plan"];owner=enrollment["owner"]
        id=cap.hash_value({"domain":"cooperative-plan-journal-v1","request":plan["request"]})
        old=v2.existing(store.db,id,kind)
        if old is not None:
            decision.verify_plan_event(old,enrollment,pins)
            if old["plan"]!=plan or {o:p for o,p in old["votes"].items() if o!=owner}!=request["votes"]:
                raise ValueError("cooperative certificate replay conflict")
            return None,old
        round_value=cooperative_round(Path(key).parent,owner,pins)
        if round_value!=plan["round"]: raise ValueError("cooperative frame round changed")
        for peer,proof in request["votes"].items():
            decision.read_approval(plan,peer,proof,pins,now)
        local=decision.approve_plan(store,key,pins,plan,round_value,now)
        after,event=decision.prepare_plan(store,plan,{**request["votes"],owner:local},pins,round_value,now)
        if after is not None: v2.validate_save(store.db,after,event,now=now)
        return after,event
    if kind in contact.KINDS:
        activation=v2.target_activation(control_master(store.root))
        after,event=contact.prepare(store,request,key,bilateral_pins(request,key,pins),repo,enrollment,now,activation)
        if after is not None: v2.validate_save(store.db,after,event)
        return after,event
    if kind in resource.KINDS:
        if os.environ.get("NEONOCEAN_SHARED_RESOURCE_FRAME")!="1":
            raise ValueError("resource frame opt-in required")
        activation=v2.target_activation(control_master(store.root))
        after,event=resource.prepare(store,request,key,pins,repo,enrollment,now,activation)
        if after is not None: v2.validate_save(store.db,after,event)
        return after,event
    if kind=="cancel_expired" and set(request)=={"kind","offer"}:
        offered=request["offer"];o=cap.read_offer(offered,pins)
        if now<o["expiresAt"]: raise ValueError("v2 offer not expired")
        proof=v2.prepare_cancel(store,enrollment,key,pins,offered)
        return None,{"id":o["id"],"kind":"cancel_expired","proof":proof}
    if kind=="export" and set(request)=={"kind","offer","targetSnapshot"}:
        offered=request["offer"];o=cap.read_offer(offered,pins)
        old=v2.existing(store.db,o["id"],"export")
        if old is not None:
            if old["capsule"]["body"]["offer"]!=offered: raise ValueError("v2 frame export conflict")
            return None,old
        if v2.cancelled_offer(store.root,enrollment,offered,pins) is not None:
            raise ValueError("v2 offer cancelled before debit")
        returning=v2.authorize_generation(store.db,"export",o,enrollment["scope"])
        after,capsule=cap.debit(current,request["targetSnapshot"],offered,key,pins,enrollment["scope"],repo,now,returning=cap.is_return(o))
        event={"id":o["id"],"kind":"export","subject":o["subject"],"capsule":capsule,"receipt":None}
    elif kind=="refuse" and set(request)=={"kind","capsule"}:
        capsule=request["capsule"];body,o=cap.read_capsule(capsule,pins)
        if enrollment["owner"]!=o["target"] or enrollment["scope"]!=o["targetScope"]:
            raise ValueError("v2 refusal target scope")
        old=v2.existing(store.db,o["id"],"refusal")
        if old is not None:
            if old["capsule"]!=capsule: raise ValueError("v2 refusal replay conflict")
            return None,old
        proof=cap.signed("refused",cap.refusal_body(capsule),key)
        event=v2.terminal_event("refusal",capsule,proof,pins)
        after=current["data"]
    elif kind=="refund" and set(request)=={"kind","capsule","proof"}:
        capsule=request["capsule"];body,o=cap.read_capsule(capsule,pins)
        proof=cap.verify_refusal(capsule,request["proof"],pins)
        if enrollment["owner"]!=o["source"] or enrollment["scope"]!=body["sourceScope"]:
            raise ValueError("v2 refund source scope")
        event=v2.terminal_event("refund",capsule,proof,pins)
        old=v2.existing(store.db,event["id"],"refund")
        if old is not None:
            if old!=event: raise ValueError("v2 refund replay conflict")
            return None,old
        prior=v2.existing(store.db,o["id"],"export")
        if prior is None or prior["capsule"]!=capsule: raise ValueError("v2 refund source export missing")
        delivery=v2.directory(store.root)/("v2-delivery-"+o["id"]+".json")
        if delivery.exists() or delivery.is_symlink(): raise ValueError("v2 refund already delivered")
        after=cap.credit(current,capsule,key,pins,enrollment["scope"],repo,now,returning=cap.is_return(o),refusal=proof,
                         refund_tombstone=v2.refund_archive_tombstone(store,current,capsule))
    elif kind=="import" and set(request)=={"kind","capsule"}:
        capsule=request["capsule"];body,o=cap.read_capsule(capsule,pins)
        old=v2.existing(store.db,o["id"],"import")
        if old is not None:
            if old["capsule"]!=capsule: raise ValueError("v2 frame import conflict")
            return None,old
        returning=v2.authorize_generation(store.db,"import",o,enrollment["scope"],source_scope=body["sourceScope"])
        if not cap.is_return(o) and store.db.execute("SELECT 1 FROM lineage_archive WHERE uuid=? LIMIT 1",(o["subject"],)).fetchone():
            raise ValueError("v2 archived subject conflict")
        after=cap.credit(current,capsule,key,pins,enrollment["scope"],repo,now,returning=cap.is_return(o),
                         return_tombstone=v2.return_archive_tombstone(store,current,o) if cap.is_return(o) else None)
        receipt=cap.signed("imported",{"version":2,"id":o["id"],"capsuleDigest":cap.hash_value(capsule),"targetScope":o["targetScope"]},key)
        event={"id":o["id"],"kind":"import","subject":o["subject"],"capsule":capsule,"receipt":receipt}
    else: raise ValueError("v2 frame request kind")
    v2.validate_save(store.db,after,event)
    return after,event

def control_master(root):
    from .worlds import Worlds
    master=Path(os.environ.get("NEONOCEAN_WORLD_MASTER") or root)
    worlds=Worlds(master)
    if worlds.world_root(worlds.context()["worldId"]).resolve()!=root.resolve() or worlds.transitioning():
        raise ValueError("v2 frame control scope")
    return master

def allowed_certificates(config,env=os.environ):
    """Return exactly the configured certificates still authorized locally."""
    from .shared_auto import read_policy
    try:
        cfg=read_config(config);configured=set(certificates(cfg))
        path=env.get("NEONOCEAN_SHARED_POLICY")
        if not path: return configured if not env.get("NEONOCEAN_RELEASE_ROOT") else set()
        policy,_,_=read_policy(Path(path))
        return configured & set(policy["certificates"]) if policy["enabled"] else set()
    except (ValueError,OSError,KeyError,TypeError,RecursionError):
        return set()


def policy_allowed(config,env=os.environ,*,peer=None):
    approved=allowed_certificates(config,env)
    if not approved: return False
    if peer is None: return True
    try: return peer in tls.Trust(sorted(approved)).pins
    except (ValueError,OSError,TypeError,KeyError): return False


def remote_peer(key,pins):
    from .shared_contract import identity
    owner=identity(keys.public_key(key))
    peers=set(pins)-{owner}
    if len(peers)!=1: raise ValueError("v2 frame bilateral peer")
    return next(iter(peers))


def request_policy_allowed(config,request,key,pins,env=os.environ):
    from . import shared_group_decision as decision
    if request.get("kind")=="contact_attempt" and request["offer"]["body"].get("version")==7:
        b=request["offer"]["body"]
        return policy_allowed(config,env,peer=b["target"])
    if request.get("kind") not in decision.COOPERATIVE_KINDS or request.get("kind")==decision.COOPERATIVE_COUNTER_KIND:
        return policy_allowed(config,env,peer=remote_peer(key,pins))
    scopes=decision.validate_plan(request["certificate"]["plan"] if request["kind"]==decision.COOPERATIVE_ACTIONS_KIND else request["plan"])
    return all(policy_allowed(config,env,peer=p) for p in scopes if p!=wire_owner(key))


def control_context(root):
    from . import shared_control
    from .worlds import Worlds
    master=control_master(root)
    return Worlds(master).context(),shared_control.read(master)

EXPORT_LEASE="v2-export-lease.json"
EXPORT_LEASE_SECONDS=6

def publish_export_lease(runtime,offer,scope,revision,*,proof=None,pins=None):
    # Local owner worker only, after a successful mutually authenticated pull.
    value={"version":2,"offerDigest":cap.hash_value(offer),"scope":scope,
           "controlRevision":revision,"observed":time.monotonic()}
    if proof is not None:
        verify_export_admission(proof,offer,pins)
        value["proof"]=proof
    elif "targetActivation" in offer["body"]: raise ValueError("v2 signed admission proof required")
    atomic_private(runtime/EXPORT_LEASE,tx.canonical(value))

def export_lease_valid(runtime,offer,scope,revision,pins=None):
    try:
        value=read_private(runtime/EXPORT_LEASE,4096)
        stamp=value["observed"]
        fields={"version","offerDigest","scope","controlRevision","observed"}
        if "proof" in value:
            verify_export_admission(value["proof"],offer,pins)
        elif "targetActivation" in offer["body"]: return False
        return (set(value) in (fields,fields|{"proof"})
                and type(value["version"]) is int and value["version"]==2
                and value["offerDigest"]==cap.hash_value(offer) and value["scope"]==scope
                and type(value["controlRevision"]) is int and value["controlRevision"]==revision
                and type(stamp) in (float,int) and math.isfinite(stamp)
                and 0<=time.monotonic()-stamp<EXPORT_LEASE_SECONDS)
    except (ValueError,OSError,TypeError,KeyError,AttributeError,RecursionError):
        return False

def verify_export_admission(proof,offer,pins):
    if "rows" in offer["body"]:
        from . import shared_resource_v2 as resource
        return resource.verify_admission(proof,offer,pins)
    return cap.verify_admission(proof,offer,pins)


def dynamic_peer_admission(runtime,offered,scope,revision,kind,env=os.environ,*,identity_root=None):
    """Opt-in dynamic topology must still be fresh at actual donor commit.

    No network operations under the frame lock. Committed credits and
    terminal recovery do not depend on observation visibility.
    """
    path=env.get("NEONOCEAN_SHARED_V2_DELIVERY_CONFIG")
    if not path: return True,None
    try:
        cfg=read_private(Path(path),32768)
        if not cfg.get("dynamicPeerAddresses",False): return True,None
        if cfg["dynamicPeerAddresses"] is not True: return False,None
        from deployment.shared_v2_delivery import config as lane_config
        from .shared_status import authenticated_addresses
        remote=offered["body"]["target"]
        lanes=[row for row in cfg["lanes"] if row["peer"]==remote and row["kind"]==kind
               and (cfg.get("version")==2 or row.get("direction")=="source")]
        if len(lanes)!=1: return False,None
        _,network=lane_config(Path(lanes[0]["config"]),dynamic_addresses=cfg["version"]==3)
        roster=cfg.get("topologyRoster")
        if "topologyRoster" in cfg:
            from . import shared_contract as wire
            from .shared_auto import read_policy
            if not wire.hex64(roster) or cfg["version"]!=3 or not env.get("NEONOCEAN_SHARED_POLICY"):
                return False,None
            # A locally stale generation must not debit even if the peer's
            # prior matching assertion is still within its mailbox lease.
            policy,_,_=read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))
            if not policy["enabled"]: return False,None
            current=tls.Trust(policy["certificates"])
            source=offered["body"]["source"]
            if source in current.pins or remote not in current.pins or wire.roster_digest({source,*current.pins})!=roster:
                return False,None
            from .shared_status import active_neighbor_authority
            if "topologyMesh" in cfg:
                from deployment.shared_combined_delivery import validate_mesh_lanes
                mesh_lanes=validate_mesh_lanes(cfg,source,current.pins,Path(path),policy=policy)
                _,network=mesh_lanes[(remote,kind,"source")]
            retained=None
            require_retained=identity_root is not None and "topologyMesh" in cfg
            if require_retained:
                from . import shared_term_journal as journal
                from . import shared_membership
                membership=shared_membership.require(identity_root,source,{source,*current.pins})
                configured_epoch=env.get("NEONOCEAN_SHARED_MEMBERSHIP_EPOCH")
                if configured_epoch is not None and configured_epoch!=membership["epoch"]: return False,None
                # Managed generated lanes must carry the supervisor epoch.
                if ".shared-provision-v1" in Path(path).parts and "generations" in Path(path).parts:
                    if configured_epoch!=membership["epoch"]: return False,None
                retained=journal.read(identity_root,source,{source,*current.pins})
                if retained is None or retained.get("membershipEpoch")!=membership["epoch"]: return False,None
                if not journal.active_hold(identity_root,source,retained): return False,None
                if not journal.activated(identity_root,source,{source,*current.pins},membership["epoch"]): return False,None
            fence=active_neighbor_authority(runtime,scope,revision,network,source,current.pins,remote,
                mesh=cfg.get("topologyMesh"),retained=retained,require_retained=require_retained)
            if fence is None: return False,None
            # Bind the exact local lane configuration as well as the session
            # generation. Retained terminal receipts need neither.
            binding={"sessionFence":fence,"config":cfg}
            if "topologyMesh" in cfg:
                binding["lanes"]=[{"peer":p,"kind":k,"direction":d,"config":mesh_lanes[(p,k,d)][0]}
                                  for p,k,d in sorted(mesh_lanes)]
            else:
                binding["lane"]=lane_config(Path(lanes[0]["config"]),dynamic_addresses=cfg["version"]==3)[0]
            return True,cap.hash_value(binding)
        return remote in authenticated_addresses(runtime,scope,revision,network,roster=roster),None
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError):
        return False,None


def dynamic_peer_available(runtime,offered,scope,revision,kind,env=os.environ):
    return dynamic_peer_admission(runtime,offered,scope,revision,kind,env)[0]


def managed_export_authority(runtime,event,scope,revision,pins,*,identity_root=None):
    from . import shared_group_decision as decision
    if event["kind"]==decision.COOPERATIVE_COUNTER_KIND: return True,None
    if event["kind"] in decision.COOPERATIVE_KINDS:
        plan=event["plan"];owner=plan["target"]["owner"]
        try:
            if cooperative_round(identity_root,owner,pins)!=plan["round"]: return False,None
            fences={}
            for peer in sorted(decision.validate_plan(plan)):
                if peer==owner: continue
                allowed,fence=dynamic_peer_admission(runtime,{"body":{"source":owner,"target":peer}},
                    scope,revision,"resident",identity_root=identity_root)
                if not allowed or fence is None: return False,None
                fences[peer]=fence
            return True,cap.hash_value({"round":plan["round"],"fences":fences})
        except (ValueError,KeyError,TypeError,OSError): return False,None
    if event["kind"]=="contact_attempt" or (event["kind"]=="contact_result" and event["result"]["body"]["outcome"]=="hit"):
        offered=event["attempt"]["body"]["offer"]
        if event["kind"]=="contact_result":
            b=offered["body"];offered={"body":{**b,"source":b["target"],"target":b["source"]}}
        allowed,fence=dynamic_peer_admission(runtime,offered,scope,revision,"resident",identity_root=identity_root)
        return allowed and fence is not None,fence
    if event["kind"]=="resource_debit":
        offered=event["debit"]["body"]["offer"]
        allowed,fence=dynamic_peer_admission(runtime,offered,scope,revision,"resource",identity_root=identity_root)
        return allowed and export_lease_valid(runtime,offered,scope,revision,pins),fence
    if event["kind"]!="export": return True,None
    offered=event["capsule"]["body"]["offer"]
    allowed,fence=dynamic_peer_admission(runtime,offered,scope,revision,"resident",identity_root=identity_root)
    if not allowed: return False,None
    if not os.environ.get("NEONOCEAN_RELEASE_ROOT"): return True,fence
    return "targetActivation" in offered["body"] and export_lease_valid(runtime,offered,scope,revision,pins),fence


def managed_export_allowed(runtime,event,scope,revision,pins):
    return managed_export_authority(runtime,event,scope,revision,pins)[0]

def plan(root,runtime,config,base,repo,now=None):
    key,pins=context(root,runtime,config)
    scope,control=control_context(root)
    request=read_private(runtime/"v2-frame-request.json",REQUEST_LIMIT)
    pins=request_pins(request,key,pins)
    if control["paused"] or not request_policy_allowed(config,request,key,pins):
        raise ValueError("v2 sharing paused or peer policy denied")
    stamp=time.time() if now is None else now
    topology_fence=None
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        data,event=prepare(store,request,key,pins,repo,base,stamp)
        if data is not None and event["kind"]=="export":
            from . import shared_ownership_trail as trail
            offered=event["capsule"]["body"]["offer"]["body"]
            if trail.historical(offered): trail.require_current_trust(offered,trail.trust_view(pins)[0])
        if data is not None:
            allowed,topology_fence=managed_export_authority(runtime,event,scope,control["revision"],pins,identity_root=Path(key).parent)
            if not allowed: raise ValueError("v2 fresh peer lease required")
    finally: store.close()
    # The uncommitted signature remains in this private local candidate.
    # The TLS listener only reads committed journal rows.
    value={"version":2,"base":base,"stamp":stamp,"requestDigest":cap.hash_value(request),"data":data,"event":event,"scope":scope,"controlRevision":control["revision"]}
    if topology_fence is not None: value["topologyFence"]=topology_fence
    raw=tx.canonical(value)
    if len(raw)>PLAN_LIMIT: raise ValueError("v2 frame plan budget")
    atomic_private(runtime/"v2-frame-plan.json",raw)
    return value

def reject_before_commit(runtime,base,detail,error="precommit_expired"):
    # Only call before any authoritative write has been attempted.
    # The engine may keep the already-flushed head and retry independently.
    result={"version":2,"ok":False,"base":base,"error":error,"detail":detail}
    atomic_private(runtime/"v2-frame-result.json",tx.canonical(result))
    return result

def debit_expired(event,now):
    if event["kind"]=="contact_ack" and "counterReceipt" in event:
        receipt=event["counterReceipt"]["body"]
        if receipt["status"]=="applied": return now>=receipt["expiresAt"]
    if event["kind"]=="cooperative_plan": return now>=event["plan"]["expiresAt"]
    if event["kind"]=="cooperative_actions":
        from .shared_contact import cooperative_action_deadline
        return (now>=event["plan"]["expiresAt"] or any(now>=cooperative_action_deadline(
            proof["body"],proof["body"]["offer"]["body"]) for proof in event["actions"].values()))
    if event["kind"]=="contact_attempt":
        offer=event["attempt"]["body"]["offer"]["body"]
        return now>=min(offer["expiresAt"],offer["certificate"]["plan"]["expiresAt"]) if offer["version"]==7 else now>=offer["expiresAt"]
    if event["kind"]=="contact_result" and event["result"]["body"]["outcome"]=="hit":
        from .shared_contact import CONTACT_TTL
        d=event["attempt"]["body"]
        return now>=min(d["offer"]["body"]["expiresAt"],d["at"]+CONTACT_TTL)
    if event["kind"]=="resource_debit":
        from .shared_capture_meal import bind_offer
        offer=event["debit"]["body"]["offer"]["body"]
        tag=bind_offer(offer)
        return now>=min(offer["expiresAt"],tag["expiresAt"]) if tag is not None else now>=offer["expiresAt"]
    return event["kind"]=="export" and now>=event["capsule"]["body"]["offer"]["body"]["expiresAt"]


def terminal_too_early(event,now):
    from .shared_resource_v2 import REFUSAL_GRACE
    if event["kind"]=="resource_cancel":
        return now<event["debit"]["body"]["expiresAt"]
    if event["kind"]=="resource_refuse":
        return now<event["debit"]["body"]["offer"]["body"]["expiresAt"]+REFUSAL_GRACE
    return False


def require_native_closing(value,closing):
    """Foreground result binding, not a new network protocol or ledger.

    Native staging is mandatory for a fresh V7 payment or applied counter.
    The helper verifies the signed candidate and the actual staged scalar;
    an ACK replay does not ask Native to debit the already committed state.
    """
    event=value["event"];expected=None
    if value["data"] is not None:
        if event["kind"]=="contact_attempt":
            body=event["attempt"]["body"];offer=body["offer"]["body"]
            if offer["version"]==7:
                expected={"subject":offer["actor"],"field":1,"value":body["sourceVital"]["after"]}
        elif event["kind"]=="contact_ack" and "counterReceipt" in event:
            body=event["counterReceipt"]["body"]
            if body["status"]=="applied":
                expected={"subject":body["subject"],"field":0,"value":body["after"]}
    if expected is None:
        if closing not in (None,{}): raise ValueError("unexpected native closing evidence")
        return
    if (not isinstance(closing,dict) or set(closing)!={"subject","field","value","base","requestDigest","event"}
            or closing["base"]!=value["base"] or closing["requestDigest"]!=value["requestDigest"]
            or closing["event"]!=event["id"] or closing["subject"]!=expected["subject"]
            or type(closing["field"]) is not int or closing["field"]!=expected["field"]
            or type(closing["value"]) not in (float,int) or not math.isfinite(closing["value"])
            or not math.isclose(closing["value"],expected["value"],rel_tol=0,abs_tol=1e-9)):
        raise ValueError("missing or mismatched foreground native closing")
    resident=next((r for r in value["data"]["world"]["creatures"] if r["uuid"]==expected["subject"]),None)
    field="health" if expected["field"]==0 else "energy"
    if resident is None or not math.isclose(resident[field],closing["value"],rel_tol=0,abs_tol=1e-9):
        raise ValueError("native closing does not bind adopted candidate")


def commit(root,runtime,config,base,repo,*,native_closing=None):
    key,pins=context(root,runtime,config)
    request=read_private(runtime/"v2-frame-request.json",REQUEST_LIMIT)
    pins=request_pins(request,key,pins)
    value=read_private(runtime/"v2-frame-plan.json",PLAN_LIMIT)
    fields={"version","base","stamp","requestDigest","data","event","scope","controlRevision"}
    from .shared_contract import hex64
    if (not isinstance(value,dict) or set(value) not in (fields,fields|{"topologyFence"})
            or ("topologyFence" in value and not hex64(value["topologyFence"]))
            or type(value["version"]) is not int or value["version"]!=2
            or value["base"]!=base or value["requestDigest"]!=cap.hash_value(request)):
        raise ValueError("v2 frame plan binding")
    if type(value["stamp"]) not in (int,float) or not math.isfinite(value["stamp"]) or not 0<=time.time()-value["stamp"]<=30:
        return reject_before_commit(runtime,base,"v2 frame plan expired")
    store=WorldStore(root)
    try:
        data,event=prepare(store,request,key,pins,repo,base,value["stamp"])
        if data!=value["data"] or event!=value["event"]: raise ValueError("v2 frame candidate changed")
        try: require_native_closing(value,native_closing)
        except (ValueError,KeyError,TypeError) as exc:
            return reject_before_commit(runtime,base,str(exc),"precommit_paused")
        if data is not None or event["kind"]=="cancel_expired":
            # Recheck deadline at actual debit, not only candidate preparation.
            if debit_expired(event,time.time()):
                return reject_before_commit(runtime,base,"v2 frame offer expired before commit")
            from . import shared_control
            try: master=control_master(root)
            except (ValueError,OSError):
                return reject_before_commit(runtime,base,"world activation changed","precommit_paused")
            with shared_control.transaction_admission(master,os.environ.get("NEONOCEAN_SHARED_POLICY")) as admitted:
                if not admitted or not request_policy_allowed(config,request,key,pins):
                    return reject_before_commit(runtime,base,"sharing paused, policy denied or control busy","precommit_paused")
                if data is not None and event["kind"]=="export":
                    from . import shared_ownership_trail as trail
                    offered=event["capsule"]["body"]["offer"]["body"]
                    if trail.historical(offered):
                        try: trail.require_current_trust(offered,trail.trust_view(pins)[0])
                        except (OSError,ValueError,KeyError,TypeError):
                            return reject_before_commit(runtime,base,"historical intermediary trust denied","precommit_paused")
                try: scope,control=control_context(root)
                except (ValueError,OSError):
                    return reject_before_commit(runtime,base,"world activation changed","precommit_paused")
                if scope!=value["scope"] or control["revision"]!=value["controlRevision"]:
                    return reject_before_commit(runtime,base,"stale activation or owner control revision","precommit_paused")
                try:
                    fresh_key,fresh_pins=context(root,runtime,config)
                    if fresh_key!=key or request_pins(request,fresh_key,fresh_pins)!=pins:
                        raise ValueError("v2 frame peer authority changed")
                except (ValueError,OSError,KeyError,TypeError):
                    return reject_before_commit(runtime,base,"peer authority changed","precommit_paused")
                from contextlib import nullcontext
                from . import shared_term_journal as journal
                new_debit=data is not None and (event["kind"] in ("export","resource_debit","contact_attempt","cooperative_plan","cooperative_actions") or (event["kind"]=="contact_result" and event["result"]["body"]["outcome"]=="hit"))
                # Hold the same identity lock as voting through SQLite save.
                # Terminal settlement does not depend on this lock.
                gate=journal.admission(Path(key).parent) if new_debit else nullcontext(True)
                with gate as term_admitted:
                    if not term_admitted:
                        return reject_before_commit(runtime,base,"shared term vote or commit busy","precommit_paused")
                    allowed,topology_fence=managed_export_authority(runtime,event,scope,control["revision"],pins,identity_root=Path(key).parent)
                    if not allowed:
                        return reject_before_commit(runtime,base,"peer lease expired","precommit_paused")
                    if topology_fence!=value.get("topologyFence"):
                        return reject_before_commit(runtime,base,"shared topology generation changed; replan","precommit_paused")
                    if debit_expired(event,time.time()):
                        return reject_before_commit(runtime,base,"v2 frame offer expired before commit")
                    if terminal_too_early(event,time.time()):
                        return reject_before_commit(runtime,base,"resource terminal deadline changed")
                    if event["kind"]=="cancel_expired":
                        if time.time()<request["offer"]["body"]["expiresAt"]:
                            return reject_before_commit(runtime,base,"v2 expiry clock changed")
                        enrollment=v2.guard(store.root,store.db)
                        v2.persist_cancel(store,enrollment,key,pins,request["offer"],event["proof"])
                        sid=base
                    else:
                        sid=store.save(data,expected_head=base,_v2_event=event)
        else: sid=base
        result={"version":2,"ok":True,"base":base,"snapshotId":sid,"id":event["id"],"changed":data is not None}
        atomic_private(runtime/"v2-frame-result.json",tx.canonical(result))
        return result
    finally: store.close()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("operation",choices=["plan","commit"])
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--runtime",type=Path,required=True)
    p.add_argument("--config",type=Path,required=True)
    p.add_argument("--head",type=int,required=True)
    p.add_argument("--native-closing",type=json.loads,default=None)
    a=p.parse_args();repo=Path(__file__).resolve().parents[1]
    if a.operation=="plan":
        # Rejection here cannot have applied an ecological transaction.
        try: plan(a.root,a.runtime,a.config,a.head,repo)
        except (ValueError,KeyError,TypeError,OSError,AttributeError) as exc:
            atomic_private(a.runtime/"v2-frame-result.json",tx.canonical({"version":2,"ok":False,"error":"plan_rejected","detail":str(exc)[:240]}))
            return
    else: commit(a.root,a.runtime,a.config,a.head,repo,native_closing=a.native_closing)

if __name__=="__main__": main()
