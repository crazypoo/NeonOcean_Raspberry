"""Recover an outstanding bilateral escrow from committed history.

The only remote operation reads a bounded committed debit. Never restore a
resident or resource from a timeout, an offer cache, or unsigned absence.
The caller still uses the original target frame and signed terminal protocol.
"""
import secrets
import socket
from pathlib import Path
from . import shared_v2_store as v2, shared_v2_capsule as cap
from . import shared_resource_journal as journal, shared_resource_v2 as resource
from . import shared_tls as tls, shared_peer as peer, shared_contract as wire
from .worlds import Worlds
from .world_store import WorldStore

LIMIT=cap.LIMIT+8192
REQUEST="shared_pending_escrow_v2"


def pending(master,key,pins,remote,kind,*,scope=None,target_scope=None,after_id=None):
    """Read one unresolved donor transaction from the active, anchored DB.

    Historical settled rows are not candidates. A missing or incompatible
    pin is an error, never evidence that a transaction was refunded.
    """
    if kind not in ("resident","resource"): raise ValueError("escrow recovery kind")
    if after_id is not None and not wire.hex64(after_id):
        raise ValueError("escrow recovery cursor")
    if target_scope is not None and not wire.hex64(target_scope):
        raise ValueError("escrow recovery target scope")
    worlds=Worlds(master);opening=worlds.context()
    if worlds.transitioning() or (scope is not None and opening!=scope):
        raise ValueError("escrow recovery activation")
    root=worlds.world_root(opening["worldId"])
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,opening,key);owner=auth["owner"]
        if set(pins)!={owner,remote}: raise ValueError("escrow recovery bilateral keys")
        if kind=="resident":
            # Unresolved departures are deliberately never cold-archived.
            if after_id is None:
                rows=store.db.execute("SELECT id FROM "+v2.TABLE+" WHERE kind='export' ORDER BY id LIMIT ?",(2*v2.MAX_EVENTS+1,))
            else:
                # Wrap at the end; a permanently absent receipt must not
                # starve later committed departures for the same peer.
                rows=store.db.execute("SELECT id FROM "+v2.TABLE+" WHERE kind='export' ORDER BY CASE WHEN id>? THEN 0 ELSE 1 END,id LIMIT ?",(after_id,2*v2.MAX_EVENTS+1))
            for (id,) in rows:
                event=v2.existing(store.db,id,"export")
                capsule=event["capsule"];offer=capsule["body"]["offer"]["body"]
                if (offer["source"],offer["target"])!=(owner,remote): continue
                body,o=cap.read_capsule(capsule,pins)
                if target_scope is not None and o["targetScope"]!=target_scope: continue
                if body["sourceScope"]!=auth["scope"]: raise ValueError("escrow recovery source scope")
                if v2.existing(store.db,v2.refund_id(capsule),"refund") is not None: continue
                from . import shared_settlement as settlement
                try: receipt=settlement.private_read(v2.directory(root)/("v2-delivery-"+id+".json"))
                except FileNotFoundError: receipt=None
                if receipt is not None:
                    from .shared_v2_link import verify_receipt
                    verify_receipt(receipt,capsule,o,pins)
                    continue
                result=capsule;break
            else: result=None
        else:
            if after_id is None:
                rows=store.db.execute("SELECT id,payload FROM "+v2.TABLE+" WHERE kind='resource_debit' ORDER BY id LIMIT ?",(v2.MAX_RESOURCE_EVENTS+1,))
            else:
                rows=store.db.execute("SELECT id,payload FROM "+v2.TABLE+" WHERE kind='resource_debit' ORDER BY CASE WHEN id>? THEN 0 ELSE 1 END,id LIMIT ?",(journal.event_id("resource_debit",after_id),v2.MAX_RESOURCE_EVENTS+1))
            import json
            for id,raw in rows:
                value=json.loads(raw)
                offer=value["debit"]["body"]["offer"]["body"]
                if (offer["source"],offer["target"])!=(owner,remote): continue
                event=journal.existing(store.db,"resource_debit",offer["id"])
                body,_,historical=journal.verify(event)
                if historical!=pins or body["sourceScope"]!=auth["scope"] or event["id"]!=id:
                    raise ValueError("resource recovery source scope")
                if target_scope is not None and body["targetScope"]!=target_scope: continue
                if journal.existing(store.db,"resource_settle",body["id"]) is not None or journal.existing(store.db,"resource_refund",body["id"]) is not None: continue
                result=event["debit"];break
            else: result=None
    finally: store.close()
    if worlds.context()!=opening or worlds.transitioning(): raise ValueError("escrow recovery activation changed")
    return result


def read_payload(payload,kind,source,target,pins,*,target_scope=None):
    if payload is None: return None
    if kind=="resident": body,offer=cap.read_capsule(payload,pins)
    elif kind=="resource": body,offer=resource.read_debit(payload,pins)
    else: raise ValueError("escrow recovery kind")
    if (offer["source"],offer["target"])!=(source,target):
        raise ValueError("escrow recovery payload role")
    if target_scope is not None and offer["targetScope"]!=target_scope:
        raise ValueError("escrow recovery payload target scope")
    return body["offer"]


def reply(endpoint,sock,request,kind):
    """Used only after mutual TLS and exact peer authentication."""
    fields={"kind","lane","source","target","nonce"}
    if (not isinstance(request,dict) or set(request) not in (fields,fields|{"targetScope"})
            or request["kind"]!=REQUEST or request["lane"]!=kind
            or (request["source"],request["target"])!=(endpoint.owner,endpoint.remote)
            or not wire.hex64(request["nonce"])
            or ("targetScope" in request and not wire.hex64(request["targetScope"]))):
        raise ValueError("escrow recovery query")
    endpoint.require_policy()
    payload=pending(endpoint.master,endpoint.key,endpoint.pins,endpoint.remote,kind,
                    scope=endpoint.scope,target_scope=request.get("targetScope"))
    body={"version":2,"lane":kind,"source":endpoint.owner,"target":endpoint.remote,
          "nonce":request["nonce"],"payloadDigest":cap.hash_value(payload)}
    if "targetScope" in request: body["targetScope"]=request["targetScope"]
    proof=cap.signed("pending-escrow-recovery",body,endpoint.key)
    endpoint.require_policy()
    if Worlds(endpoint.master).context()!=endpoint.scope: raise ValueError("escrow recovery world changed")
    tls.send(sock,{"payload":payload,"proof":proof},LIMIT)


def fetch(identity_root,trust,network,address,port,kind,*,target_scope=None):
    """Read a nonce-bound pending proof from a configured donor only."""
    from .shared_v2_link import ALPN as resident_alpn
    from .shared_resource_link import ALPN as resource_alpn
    if kind not in ("resident","resource"): raise ValueError("escrow recovery kind")
    alpn=resident_alpn if kind=="resident" else resource_alpn
    ctx,local=tls.context(identity_root,trust,False)
    _,owner,pub=local
    if len(trust.pins)!=1 or owner in trust.pins: raise ValueError("escrow recovery exact peer")
    remote=next(iter(trust.pins));pins={owner:pub,remote:bytes.fromhex(trust.pins[remote])}
    ctx.set_alpn_protocols([alpn])
    address=peer.private_endpoint(address,network)
    if type(port) is not int or not 1<=port<=65535: raise ValueError("escrow recovery port")
    nonce=secrets.token_hex(32)
    request={"kind":REQUEST,"lane":kind,"source":remote,"target":owner,"nonce":nonce}
    if target_scope is not None:
        if not wire.hex64(target_scope): raise ValueError("escrow recovery target scope")
        request["targetScope"]=target_scope
    with socket.create_connection((address,port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            identity,remote_pub=trust.identify(sock.getpeercert(binary_form=True))
            if identity!=remote or remote_pub!=pins[remote] or sock.selected_alpn_protocol()!=alpn:
                raise ValueError("escrow recovery TLS identity")
            tls.send(sock,request,2048)
            answer=tls.receive(sock,LIMIT)
    if not isinstance(answer,dict) or set(answer)!={"payload","proof"}: raise ValueError("escrow recovery envelope")
    payload=answer["payload"]
    expected={"version":2,"lane":kind,"source":remote,"target":owner,"nonce":nonce,"payloadDigest":cap.hash_value(payload)}
    if target_scope is not None: expected["targetScope"]=target_scope
    if cap.verify("pending-escrow-recovery",answer["proof"],remote,pins)!=expected:
        raise ValueError("escrow recovery proof binding")
    return read_payload(payload,kind,remote,owner,pins,target_scope=target_scope)


RECEIPT_ALPN="neonocean-resident-receipt-v1"
RECEIPT_LIMIT=4096


def receipt_reply(master,scope,key,owner,remote,pins,sock,guard):
    """Return only an already committed target import, resource credit or refusal receipt.

    This independent read-only route does not require an active migration
    lane or compatible current simulation descriptor. No source capsule,
    snapshot, new invitation or mutation can be returned.
    """
    if not guard(): raise ValueError("receipt recovery policy")
    request=tls.receive(sock,RECEIPT_LIMIT)
    if (set(request)!={"kind","id","digest","targetScope","nonce"}
            or request["kind"] not in ("resident_receipt_query","resource_receipt_query")
            or any(not wire.hex64(request[k]) for k in ("id","digest","targetScope","nonce"))
            or set(pins)!={owner,remote}):
        raise ValueError("receipt recovery query")
    worlds=Worlds(master)
    if worlds.transitioning() or worlds.context()!=scope: raise ValueError("receipt recovery scope")
    store=WorldStore(worlds.world_root(scope["worldId"]),readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,scope,key)
        if auth["owner"]!=owner or auth["scope"]!=request["targetScope"]:
            raise ValueError("receipt recovery target scope")
        receipt=None
        if request["kind"]=="resource_receipt_query":
            credit=journal.existing(store.db,"resource_credit",request["id"])
            refusal=journal.existing(store.db,"resource_refuse",request["id"])
            if credit is not None and refusal is not None:
                raise ValueError("resource recovery conflicting terminal records")
            event=credit if credit is not None else refusal
            if event is not None:
                o,_,historical_pins=journal.verify(event)
                journal.bind_owner(event,o,historical_pins,auth)
                if (historical_pins!=pins or (o["source"],o["target"],o["targetScope"])!=(remote,owner,auth["scope"])
                        or cap.hash_value(event["debit"]["body"]["offer"])!=request["digest"]):
                    raise ValueError("resource recovery exact debit binding")
                receipt=event["receipt"]
        elif v2.retained_kind(store.db,request["id"])=="import":
            event=v2.existing(store.db,request["id"],"import")
            capsule=event["capsule"];body,o=cap.read_capsule(capsule,pins)
            if ((o["source"],o["target"],o["targetScope"])!=(remote,owner,auth["scope"])
                    or cap.hash_value(body["offer"])!=request["digest"]):
                raise ValueError("receipt recovery exact import binding")
            from .shared_v2_link import verify_receipt
            receipt=verify_receipt(event["receipt"],capsule,o,pins)
    finally: store.close()
    if not guard() or worlds.context()!=scope or worlds.transitioning():
        raise ValueError("receipt recovery activation changed")
    tls.send(sock,{"kind":request["kind"].replace("_query","_result"),"id":request["id"],"nonce":request["nonce"],"receipt":receipt},RECEIPT_LIMIT)


def retain_receipt(master,scope,key,pins,capsule,receipt,policy,guard):
    """Local owner persists a verified terminal receipt, not a world edit.

    Serialize against pause, trust revocation and frame commits; recheck
    the anchored export and refund absence after network I/O.
    """
    from . import shared_control as control, shared_settlement as settlement
    from .shared_v2_link import verify_receipt
    body,o=cap.read_capsule(capsule,pins)
    verify_receipt(receipt,capsule,o,pins)
    worlds=Worlds(master)
    with control.transaction_admission(master,policy) as admitted:
        if not admitted or not guard() or worlds.context()!=scope or worlds.transitioning():
            raise ValueError("receipt recovery local admission")
        root=worlds.world_root(scope["worldId"])
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.owner_scope(store,scope,key)
            event=v2.existing(store.db,o["id"],"export")
            if (auth["owner"]!=o["source"] or auth["scope"]!=body["sourceScope"]
                    or event is None or event["capsule"]!=capsule
                    or v2.existing(store.db,v2.refund_id(capsule),"refund") is not None):
                raise ValueError("receipt recovery source export changed")
            if not guard() or worlds.context()!=scope or worlds.transitioning():
                raise ValueError("receipt recovery source activation changed")
            path=v2.directory(root)
            settlement.put_once(path,"v2-delivery-"+o["id"]+".json",receipt)
        finally: store.close()
    return True


def recover_receipt(master,scope,identity_root,trust,network,address,port,policy,guard,*,cursors=None,kind="resident",runtime=None,frame_config=None):
    """One bounded authenticated query, using a discovered endpoint as a hint.

    Only send the request after the exact TLS certificate identifies an
    already approved peer with a pending local export. No remote result
    (including absence) can authorize a refund or a new transfer.
    """
    if kind not in ("resident","resource"): raise ValueError("receipt recovery kind")
    if not guard(): return False
    if kind=="resource" and (runtime is None or frame_config is None): return False
    ctx,local=tls.context(identity_root,trust,False)
    key,owner,pub=local
    candidates={}
    for remote,pin in trust.pins.items():
        if not guard(): return False
        pins={owner:pub,remote:bytes.fromhex(pin)}
        capsule=pending(master,key,pins,remote,kind,scope=scope,after_id=cursors.get(remote) if cursors is not None else None)
        if capsule is not None: candidates[remote]=(pins,capsule)
    if not candidates: return False
    if type(port) is not int or not 1<=port<=65535: raise ValueError("receipt recovery port")
    ctx.set_alpn_protocols([RECEIPT_ALPN])
    with socket.create_connection((peer.private_endpoint(address,network),port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            remote,remote_pub=trust.identify(sock.getpeercert(binary_form=True))
            if sock.selected_alpn_protocol()!=RECEIPT_ALPN or remote not in candidates or not guard():
                return False
            pins,capsule=candidates[remote]
            if pins[remote]!=remote_pub: raise ValueError("receipt recovery pin")
            body,o=(cap.read_capsule(capsule,pins) if kind=="resident" else resource.read_debit(capsule,pins))
            if cursors is not None: cursors[remote]=o["id"]
            nonce=secrets.token_hex(32)
            request={"kind":kind+"_receipt_query","id":o["id"],"digest":cap.hash_value(body["offer"]),
                     "targetScope":o["targetScope"],"nonce":nonce}
            tls.send(sock,request,RECEIPT_LIMIT)
            reply=tls.receive(sock,RECEIPT_LIMIT)
    if (set(reply)!={"kind","id","nonce","receipt"} or reply["kind"]!=kind+"_receipt_result"
            or reply["id"]!=o["id"] or reply["nonce"]!=nonce):
        raise ValueError("receipt recovery response binding")
    if reply["receipt"] is None: return False
    if kind=="resource":
        return queue_resource_terminal(master,scope,key,pins,capsule,reply["receipt"],policy,guard,runtime,frame_config)
    return retain_receipt(master,scope,key,pins,capsule,reply["receipt"],policy,guard)


def queue_resource_terminal(master,scope,key,pins,debit,receipt,policy,guard,runtime,frame_config):
    """Queue only an exact terminal proof; the owner frame alone commits it."""
    from . import shared_control as control, shared_v2_frame as frame
    _,o=resource.read_debit(debit,pins)
    try:
        resource.read_credit(debit,receipt,pins)
        request={"kind":"resource_settle","debit":debit,"receipt":receipt}
    except (ValueError,KeyError,TypeError):
        resource.read_refusal(debit,receipt,pins)
        request={"kind":"resource_refund","debit":debit,"refusal":receipt}
    worlds=Worlds(master)
    with control.transaction_admission(master,policy) as admitted:
        if not admitted or not guard() or worlds.context()!=scope or worlds.transitioning(): return False
        root=worlds.world_root(scope["worldId"])
        cfg=frame.read_config(frame_config)
        from . import shared_identity as keys
        if cfg["worldRoot"]!=str(root.resolve()) or keys.device(cfg["identityRoot"])[0]!=key:
            raise ValueError("resource recovery frame binding")
        if not frame.policy_allowed(frame_config,{"NEONOCEAN_SHARED_POLICY":str(policy)},peer=o["target"]):
            return False
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.owner_scope(store,scope,key)
            prior=journal.existing(store.db,"resource_debit",o["id"])
            if prior is None or prior["debit"]!=debit: raise ValueError("resource recovery missing exact debit")
            b,_,historical_pins=journal.verify(prior)
            journal.bind_owner(prior,b,historical_pins,auth)
            if historical_pins!=pins or any(journal.existing(store.db,k,o["id"]) is not None for k in ("resource_settle","resource_refund")):
                return False
            if not guard() or worlds.context()!=scope or worlds.transitioning(): return False
            return frame.enqueue(Path(runtime),request)
        finally: store.close()



RESIDENT_QUERIES={"escrow_query_v2","escrow_refused_v2","escrow_refunded_v2","escrow_delivered_v2","escrow_cancelled_v2"}
RESOURCE_QUERIES={"resource_query_v2","resource_refunded_v2","resource_settled_v2","resource_cancelled_v2"}


def historical(endpoint,request,kind):
    """Resolve a committed historical proof by exact ID and offer digest.

    A rotating or bootstrap listener may serve an earlier transaction only
    when that transaction belongs to its authenticated peer and active
    owner scope. No network request changes a world or creates a receipt.
    """
    queries=RESIDENT_QUERIES if kind=="resident" else RESOURCE_QUERIES
    digest_key="digest" if kind=="resident" else "offerDigest"
    if not isinstance(request,dict): return None
    cancellation=kind=="resident" and request.get("kind")=="escrow_cancelled_v2"
    fields={"kind","id",digest_key}|({"offer"} if cancellation else set())
    if (request.get("kind") not in queries
            or set(request)!=fields or not wire.hex64(request["id"])
            or not wire.hex64(request[digest_key])):
        return None
    endpoint.require_policy()
    worlds=Worlds(endpoint.master)
    root=worlds.world_root(endpoint.scope["worldId"])
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,endpoint.scope,endpoint.key)
        id=request["id"];op=request["kind"]
        if kind=="resident":
            row_kind=v2.retained_kind(store.db,id)
            if cancellation:
                offered=request["offer"];o=cap.read_offer(offered,endpoint.pins)
                if (o["id"]!=id or (o["source"],o["target"])!=(endpoint.owner,endpoint.remote)
                        or cap.hash_value(offered)!=request[digest_key] or row_kind is not None):
                    raise ValueError("historical cancellation owner or offer binding")
                result=v2.cancelled_offer(root,auth,offered,endpoint.pins)
                if result is None: return None
                endpoint.require_policy()
                if worlds.context()!=endpoint.scope or worlds.transitioning(): raise ValueError("historical cancellation activation changed")
                return result
            if row_kind not in ("export","import","refusal"): return None
            event=v2.existing(store.db,id,row_kind)
            capsule=event["capsule"];body,o=cap.read_capsule(capsule,endpoint.pins)
            if cap.hash_value(body["offer"])!=request[digest_key]: raise ValueError("historical resident offer digest")
            source=row_kind=="export"
            if (o["source"] if source else o["target"])!=endpoint.owner or (o["target"] if source else o["source"])!=endpoint.remote or (body["sourceScope"] if source else o["targetScope"])!=auth["scope"]:
                raise ValueError("historical resident owner scope")
            from .shared_v2_link import verify_receipt
            from . import shared_settlement as settlement
            if source:
                refund=v2.existing(store.db,v2.refund_id(capsule),"refund")
                if refund is not None:
                    refused=v2.verify_terminal_event(refund)
                    cap.verify_refusal(capsule,refused,endpoint.pins)
                    if op=="escrow_refunded_v2":
                        result=cap.signed("refunded",{"version":2,"id":id,"offerDigest":request[digest_key],"refusalDigest":cap.hash_value(refused)},endpoint.key)
                    elif op=="escrow_query_v2": result={**request,"kind":"escrow_result_v2","payload":None}
                    else: return None
                else:
                    try: receipt=settlement.private_read(v2.directory(root)/("v2-delivery-"+id+".json"))
                    except FileNotFoundError: receipt=None
                    if receipt is not None: verify_receipt(receipt,capsule,o,endpoint.pins)
                    if op=="escrow_delivered_v2" and receipt is not None:
                        result=cap.signed("delivered",{"version":2,"id":id,"offerDigest":request[digest_key],"receiptDigest":cap.hash_value(receipt)},endpoint.key)
                    elif op=="escrow_query_v2": result={**request,"kind":"escrow_result_v2","payload":capsule}
                    else: return None
            elif row_kind=="import" and op=="escrow_query_v2":
                result={**request,"kind":"escrow_result_v2","payload":verify_receipt(event["receipt"],capsule,o,endpoint.pins)}
            elif row_kind=="refusal" and op=="escrow_refused_v2":
                result=cap.verify_refusal(capsule,v2.verify_terminal_event(event),endpoint.pins)
            else: return None
        else:
            rows={k:journal.existing(store.db,k,id) for k in journal.KINDS}
            found=[r for r in rows.values() if r is not None]
            if not found: return None
            for event in found:
                o,_,historical_pins=journal.verify(event)
                journal.bind_owner(event,o,historical_pins,auth)
                offered=event["debit"] if event["kind"]=="resource_cancel" else event["debit"]["body"]["offer"]
                if historical_pins!=endpoint.pins or cap.hash_value(offered)!=request[digest_key]:
                    raise ValueError("historical resource owner or offer binding")
            debit=rows["resource_debit"];credit=rows["resource_credit"];refused=rows["resource_refuse"]
            settled=rows["resource_settle"];refund=rows["resource_refund"];cancel=rows["resource_cancel"]
            if op=="resource_settled_v2" and settled is not None:
                result=cap.signed("resource-v2-settled",{"version":2,"id":id,"offerDigest":request[digest_key],"receiptDigest":cap.hash_value(settled["receipt"])},endpoint.key)
            elif op=="resource_refunded_v2" and refund is not None: result=refund["receipt"]
            elif op=="resource_cancelled_v2" and cancel is not None: result=cancel["receipt"]
            elif op=="resource_query_v2":
                payload=None
                if credit is not None: payload=credit["receipt"]
                elif refused is not None: payload=refused["receipt"]
                elif debit is not None and refund is None: payload=debit["debit"]
                result={**request,"kind":"resource_result_v2","payload":payload}
            else: return None
    finally: store.close()
    endpoint.require_policy()
    if worlds.context()!=endpoint.scope or worlds.transitioning(): raise ValueError("historical escrow activation changed")
    return result
