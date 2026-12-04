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


def pending(master,key,pins,remote,kind,*,scope=None):
    """Read one unresolved donor transaction from the active, anchored DB.

    Historical settled rows are not candidates. A missing or incompatible
    pin is an error, never evidence that a transaction was refunded.
    """
    if kind not in ("resident","resource"): raise ValueError("escrow recovery kind")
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
            rows=store.db.execute("SELECT id FROM "+v2.TABLE+" WHERE kind='export' ORDER BY id LIMIT ?",(2*v2.MAX_EVENTS+1,))
            for (id,) in rows:
                event=v2.existing(store.db,id,"export")
                capsule=event["capsule"];offer=capsule["body"]["offer"]["body"]
                if (offer["source"],offer["target"])!=(owner,remote): continue
                body,o=cap.read_capsule(capsule,pins)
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
            rows=store.db.execute("SELECT id,payload FROM "+v2.TABLE+" WHERE kind='resource_debit' ORDER BY id LIMIT ?",(v2.MAX_RESOURCE_EVENTS+1,))
            import json
            for id,raw in rows:
                value=json.loads(raw)
                offer=value["debit"]["body"]["offer"]["body"]
                if (offer["source"],offer["target"])!=(owner,remote): continue
                event=journal.existing(store.db,"resource_debit",offer["id"])
                body,_,historical=journal.verify(event)
                if historical!=pins or body["sourceScope"]!=auth["scope"] or event["id"]!=id:
                    raise ValueError("resource recovery source scope")
                if journal.existing(store.db,"resource_settle",body["id"]) is not None or journal.existing(store.db,"resource_refund",body["id"]) is not None: continue
                result=event["debit"];break
            else: result=None
    finally: store.close()
    if worlds.context()!=opening or worlds.transitioning(): raise ValueError("escrow recovery activation changed")
    return result


def read_payload(payload,kind,source,target,pins):
    if payload is None: return None
    if kind=="resident": body,offer=cap.read_capsule(payload,pins)
    elif kind=="resource": body,offer=resource.read_debit(payload,pins)
    else: raise ValueError("escrow recovery kind")
    if (offer["source"],offer["target"])!=(source,target):
        raise ValueError("escrow recovery payload role")
    return body["offer"]


def reply(endpoint,sock,request,kind):
    """Used only after mutual TLS and exact peer authentication."""
    if (not isinstance(request,dict) or set(request)!={"kind","lane","source","target","nonce"}
            or request["kind"]!=REQUEST or request["lane"]!=kind
            or (request["source"],request["target"])!=(endpoint.owner,endpoint.remote)
            or not wire.hex64(request["nonce"])):
        raise ValueError("escrow recovery query")
    endpoint.require_policy()
    payload=pending(endpoint.master,endpoint.key,endpoint.pins,endpoint.remote,kind,scope=endpoint.scope)
    proof=cap.signed("pending-escrow-recovery",{"version":2,"lane":kind,"source":endpoint.owner,
        "target":endpoint.remote,"nonce":request["nonce"],"payloadDigest":cap.hash_value(payload)},endpoint.key)
    endpoint.require_policy()
    if Worlds(endpoint.master).context()!=endpoint.scope: raise ValueError("escrow recovery world changed")
    tls.send(sock,{"payload":payload,"proof":proof},LIMIT)


def fetch(identity_root,trust,network,address,port,kind):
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
    with socket.create_connection((address,port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            identity,remote_pub=trust.identify(sock.getpeercert(binary_form=True))
            if identity!=remote or remote_pub!=pins[remote] or sock.selected_alpn_protocol()!=alpn:
                raise ValueError("escrow recovery TLS identity")
            tls.send(sock,{"kind":REQUEST,"lane":kind,"source":remote,"target":owner,"nonce":nonce},2048)
            answer=tls.receive(sock,LIMIT)
    if not isinstance(answer,dict) or set(answer)!={"payload","proof"}: raise ValueError("escrow recovery envelope")
    payload=answer["payload"]
    expected={"version":2,"lane":kind,"source":remote,"target":owner,"nonce":nonce,"payloadDigest":cap.hash_value(payload)}
    if cap.verify("pending-escrow-recovery",answer["proof"],remote,pins)!=expected:
        raise ValueError("escrow recovery proof binding")
    return read_payload(payload,kind,remote,owner,pins)
