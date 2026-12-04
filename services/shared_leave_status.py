"""Owner-only pause status. Read-only, never settles or reclaims escrow."""
from pathlib import Path
import sqlite3
from . import shared_v2_store as v2, shared_v2_capsule as cap, shared_settlement as settlement, shared_tls as tls
from .shared_v2_link import verify_receipt
from .world_store import WorldStore
from .worlds import Worlds

def summarize(root,scope,peer_pins,*,paged=False,before=None):
    """Bound to the exact retained head. Unverified receipts remain unresolved."""
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.guard(root,store.db)
        if auth["worldId"]!=scope["worldId"]: raise ValueError("v2 leave scope")
        pins={**peer_pins,auth["owner"]:bytes.fromhex(auth["public"])}
        anchor=v2.ota_anchor(root,store.db)
        log=v2.events(store.db)
        pending=verified=refunded=unverified=0
        def counts(): return {"pending":0,"delivered":0,"refunded":0,"unverified":0}
        breakdown={kind:counts() for kind in ("stock","organic","mineral")}
        carcass=counts();recent=[];roles=v2.latest_roles(log)
        peer_breakdown={peer:counts() for peer in sorted(set(peer_pins)-{auth["owner"]})}
        def peer_counts(peer):
            # Retired identities are aggregated, not leaked as an unbounded
            # list of every historic device or certificate.
            return peer_breakdown.setdefault(peer if peer in peer_breakdown else "retained-other",counts())
        from . import shared_resource_journal as resource, shared_contact as contact
        contacts={"pending":0,"confirmedHits":0,"confirmedMisses":0,"unverified":0}
        for id,kind,_,_,*generation in log:
            if kind=="contact_attempt":
                import json
                from . import shared_resource_archive as archive
                value=json.loads(archive.lookup(store.db,v2.TABLE,id)[0])
                d,b,_,_=contact.verify(value,auth)
                # All contact admissions must be accounted for during leave.
                # A capture hit remains admission, not a confirmed kill.
                is_combat=b["purpose"] in ("pursuit","defense")
                ack=contact.existing(store.db,"contact_ack",b["id"])
                if ack is None:
                    if contact.cold_attempt(store.db,b["id"]):
                        contacts["unknownExpired"]=contacts.get("unknownExpired",0)+1
                    else: contacts["pending"]+=1
                else:
                    try:
                        row=contact.audit_record(ack,auth,pins)
                    except (ValueError,KeyError,TypeError):
                        contacts["pending"]+=1
                        contacts["unverified"]+=1
                    else:
                        if is_combat: contacts["confirmedHits" if row["outcome"]=="hit" else "confirmedMisses"]+=1
                continue
            if kind=="resource_debit":
                import json
                from . import shared_resource_archive as archive
                raw=archive.lookup(store.db,v2.TABLE,id)[0]
                event=json.loads(raw)
                body,_,historical=resource.verify(event)
                terminal=resource.existing(store.db,"resource_settle",body["id"])
                refund=resource.existing(store.db,"resource_refund",body["id"])
                stats=breakdown[body["kind"]];peer_stats=peer_counts(body["target"])
                has_carcass=body["kind"]=="organic" and any(row["kind"]=="carcass" for row in body["rows"])
                if terminal is None and refund is None:
                    pending+=1;stats["pending"]+=1;peer_stats["pending"]+=1
                    if has_carcass: carcass["pending"]+=1
                elif any(pins.get(peer)!=pub for peer,pub in historical.items()):
                    pending+=1;unverified+=1;stats["pending"]+=1;stats["unverified"]+=1
                    peer_stats["pending"]+=1;peer_stats["unverified"]+=1
                    if has_carcass: carcass["pending"]+=1;carcass["unverified"]+=1
                elif refund is not None:
                    refunded+=1;stats["refunded"]+=1;peer_stats["refunded"]+=1
                    if has_carcass: carcass["refunded"]+=1
                else:
                    verified+=1;stats["delivered"]+=1;peer_stats["delivered"]+=1
                    if has_carcass: carcass["delivered"]+=1
                continue
            if kind!="export": continue
            event=v2.existing(store.db,id,kind)
            capsule=event["capsule"]
            peer_stats=peer_counts(capsule["body"]["offer"]["body"]["target"])
            refund=v2.existing(store.db,v2.refund_id(capsule),"refund")
            if refund is not None:
                try:
                    body,offer=cap.read_capsule(capsule,pins)
                    if body["sourceScope"]!=auth["scope"] or offer["source"]!=auth["owner"]:
                        raise ValueError("v2 leave refund authority")
                    cap.verify_refusal(capsule,v2.verify_terminal_event(refund),pins)
                except (ValueError,OSError,TypeError,KeyError):
                    pending+=1;unverified+=1;peer_stats["pending"]+=1;peer_stats["unverified"]+=1
                else:
                    refunded+=1;peer_stats["refunded"]+=1
                continue
            if id in anchor["receipts"]:
                try:
                    body,offer=cap.read_capsule(capsule,pins)
                    if body["sourceScope"]!=auth["scope"] or offer["source"]!=auth["owner"]:
                        raise ValueError("v2 leave authority")
                    receipt=settlement.private_read(v2.directory(root)/("v2-delivery-"+id+".json"))
                    if cap.hash_value(receipt)!=anchor["receipts"][id]: raise ValueError("v2 leave receipt changed")
                    verify_receipt(receipt,capsule,offer,pins)
                except (ValueError,OSError,TypeError,KeyError):
                    unverified+=1;pending+=1;peer_stats["unverified"]+=1;peer_stats["pending"]+=1
                    continue
                else:
                    verified+=1;peer_stats["delivered"]+=1
                    if roles.get(offer["subject"])==(cap.generation(offer),"export"):
                        row={"id":id,"subject":offer["subject"],"species":body["creature"]["spec"]["id"],"generation":cap.generation(offer),"sourceHead":body["sourceHead"]}
                        if before is None or (-row["sourceHead"],id)>(-before["sourceHead"],before["id"]):
                            recent.append(row)
                            recent=sorted(recent,key=lambda r:(-r["sourceHead"],r["id"]))[:7 if paged else 6]
                    continue
            pending+=1;peer_stats["pending"]+=1
        if v2.ota_anchor(root,store.db)!=anchor: raise ValueError("v2 leave evidence changed")
        result={"available":True,"pendingExports":pending,"verifiedDeliveries":verified,
                "refundedExports":refunded,"unverifiedReceipts":unverified}
        # Keep the legacy wire shape when no resource debit exists.
        if any(any(row.values()) for row in breakdown.values()):
            result["historyCapacity"]=v2.MAX_EVENTS+v2.MAX_RESOURCE_EVENTS
            result["retainedResourceEvents"]=sum(row[1] in resource.KINDS for row in log)
            result["resourceBreakdown"]=breakdown
        # The original 128-record wire remains unchanged before archive
        # adoption. Once resident history is cold, report total retained
        # generations separately from the bounded live transaction window.
        from . import shared_resource_archive as archive
        retained_residents=len(v2.latest_resident_events(log))
        if archive.present(store.db,archive.RESIDENT_TABLE) or retained_residents>v2.MAX_EVENTS:
            result["retainedResidentEvents"]=retained_residents
        if len(peer_breakdown)>1 or "resourceBreakdown" in result or "retainedResidentEvents" in result:
            result["peerBreakdown"]=peer_breakdown
        if any(carcass.values()): result["carcassTransfers"]=carcass
        # Contact costs are final local energy expenditure, not exported
        # biomass. Do not conflate unresolved observations with escrow.
        if any(contacts.values()): result["contactBreakdown"]=contacts
        if paged:
            result["departures"]=recent[:6]
            result["next"]={k:recent[5][k] for k in ("sourceHead","id")} if len(recent)>6 else None
        elif recent: result["recentExports"]=recent
        return result
    finally: store.close()

def _trusted_pins(root,env):
    """Resolve the same authorization boundary as the resident transport.

    Return a value snapshot so changes during a long history scan can be
    rejected before publishing a projection. A revoked or disabled peer
    must not remain authorized just because its receipt was valid earlier.
    """
    path=env.get("NEONOCEAN_SHARED_V2_FRAME_CONFIG")
    if not path: return {},None
    from . import shared_v2_frame as frame
    path=Path(path)
    cfg=frame.read_config(path)
    if cfg["worldRoot"]!=str(root.resolve()): raise ValueError("v2 leave configuration scope")
    certs=frame.certificates(cfg)
    # Validate the complete configured trust set before filtering it.
    tls.Trust(certs)
    policy=None
    if env.get("NEONOCEAN_SHARED_POLICY"):
        from .shared_auto import read_policy
        policy,_,_=read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))
        allowed=set(policy["certificates"]) if policy["enabled"] else set()
    else:
        allowed=set(certs) if not env.get("NEONOCEAN_RELEASE_ROOT") else set()
    approved=[pem for pem in certs if pem in allowed]
    trust=tls.Trust(approved) if approved else None
    pins={peer:bytes.fromhex(pub) for peer,pub in trust.pins.items()} if trust is not None else {}
    return pins,(cfg,policy)


def query(master,scope,env,*,paged=False,before=None):
    """Never report an unavailable/corrupt V2 ledger as settled."""
    try:
        worlds=Worlds(master)
        if worlds.context()!=scope or worlds.transitioning(): raise ValueError("v2 leave activation")
        root=worlds.world_root(scope["worldId"])
        if not v2.present(root): return None
        opening=_trusted_pins(root,env)
        result=summarize(root,scope,opening[0],paged=paged,before=before)
        if _trusted_pins(root,env)!=opening: raise ValueError("v2 leave trust changed")
        if worlds.context()!=scope or worlds.transitioning(): raise ValueError("v2 leave activation changed")
        return result
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,RecursionError):
        return {"available":False}
