"""Explicit V2 delivery for an existing signed target offer.

Separate mutual TLS ALPN, read-only listener and bounded capsule frames.
Network queries never initiate a debit, enroll a world or mutate ecology.
Only a locally invoked target tick may acquire stopped-engine locks for credit.
"""
import socket
from pathlib import Path
from . import shared_v2_capsule as cap, shared_v2_store as v2
from . import shared_tls as tls, shared_peer as peer, shared_settlement as settlement
from .shared_terminal_link import Listener
from .worlds import Worlds
from .world_store import WorldStore

ALPN="neonocean-escrow-v2"
LIMIT=cap.LIMIT+4096
# Only the dedicated escrow ALPN and an explicitly provisioned peer may
# request this one approved snapshot. Guest observation never exposes it.
from .world_store import MAX_BYTES
OFFER_BUNDLE_LIMIT=MAX_BYTES+cap.LIMIT+16384

def validate_bundle(bundle,offered,pins):
    from .shared_transfer_plan import hash_snapshot
    from .world_store import validate
    offer=cap.read_offer(offered,pins)
    if not isinstance(bundle,dict) or set(bundle)!={"offer","targetSnapshot"} or bundle["offer"]!=offered:
        raise ValueError("v2 offer bundle binding")
    snapshot=bundle["targetSnapshot"]
    if not isinstance(snapshot,dict) or snapshot.get("snapshotId")!=offer["head"] or snapshot.get("savedAt")!=offer["headSavedAt"] or hash_snapshot(snapshot["data"])!=offer["headDigest"]:
        raise ValueError("v2 offer bundle snapshot mismatch")
    validate(snapshot["data"])
    return snapshot

def verify_receipt(receipt,capsule,offer,pins):
    expected={"version":2,"id":offer["id"],"capsuleDigest":cap.hash_value(capsule),"targetScope":offer["targetScope"]}
    if cap.verify("imported",receipt,offer["target"],pins)!=expected:
        raise ValueError("v2 delivery receipt binding")
    return receipt

def discover_offer(identity_root,trust,network,address,port,*,accept_expired=False):
    """Fetch one explicitly published offer, without a pre-known transaction ID."""
    import time
    ctx,local=tls.context(identity_root,trust,False)
    key,owner,pub=local
    if len(trust.pins)!=1 or owner in trust.pins: raise ValueError("v2 exact peer pin")
    remote=next(iter(trust.pins))
    pins={owner:pub,remote:bytes.fromhex(trust.pins[remote])}
    ctx.set_alpn_protocols([ALPN])
    address=peer.private_endpoint(address,network)
    if type(port) is not int or not 1<=port<=65535: raise ValueError("v2 delivery port")
    with socket.create_connection((address,port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            identified,remote_pub=trust.identify(sock.getpeercert(binary_form=True))
            if identified!=remote or remote_pub!=pins[remote] or sock.selected_alpn_protocol()!=ALPN:
                raise ValueError("v2 discovery TLS binding")
            tls.send(sock,{"kind":"escrow_offer_recovery_v2" if accept_expired else "escrow_offer_discovery_v2","source":owner,"target":remote},2048)
            offered=tls.receive(sock,cap.LIMIT)
    offer=cap.read_offer(offered,pins)
    if offer["source"]!=owner or offer["target"]!=remote or "targetActivation" not in offer or (not accept_expired and time.time()>=offer["expiresAt"]):
        raise ValueError("v2 discovered offer scope or expiry")
    return offered

def source_snapshot_reply(endpoint,sock,request):
    """Dedicated owner-enabled aquarium snapshot publication; no device data."""
    from .shared_contract import hex64
    from .shared_transfer_plan import hash_snapshot
    nonce=request.get("nonce")
    expected={"kind":"escrow_source_snapshot_v2","source":endpoint.owner,"target":endpoint.remote,"nonce":nonce}
    revisits=request=={**expected,"forward":True,"returns":True,"revisits":True}
    returns=request=={**expected,"forward":True,"returns":True} or revisits
    forwards=request=={**expected,"forward":True} or returns
    if (not getattr(endpoint,"publish_source_snapshot",False) or not hex64(nonce)
            or (request!=expected and not forwards)
            or (forwards and not getattr(endpoint,"publish_forward_candidates",False))):
        raise ValueError("v2 source snapshot request binding")
    endpoint.require_policy()
    activation=v2.target_activation(endpoint.master,endpoint.scope)
    worlds=Worlds(endpoint.master)
    root=worlds.world_root(endpoint.scope["worldId"])
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        enrollment=v2.owner_scope(store,endpoint.scope,endpoint.key)
        snapshot=store.load()
        body={"version":2,"source":endpoint.owner,"target":endpoint.remote,
            "nonce":nonce,"activation":activation,"sourceScope":enrollment["scope"],"head":snapshot["snapshotId"],
            "savedAt":snapshot["savedAt"],"digest":hash_snapshot(snapshot["data"])}
        opening_trust=None
        if forwards:
            body["forwardCandidates"]=v2.forward_candidates(store,enrollment,endpoint.remote)
            body["retryCandidates"]=v2.retry_candidates(store,enrollment,endpoint.remote)
            if returns: body["returnCandidates"]=v2.return_candidates(store,enrollment,endpoint.remote)
            if revisits:
                import os
                from . import shared_ownership_trail as trail
                # Full owner-approved roster, not only adjacent lane pins.
                # Intermediate owners do not receive transport authority.
                opening_trust=trail.trust_view(endpoint.pins,os.environ)
                approved=opening_trust[0]
                extra=trail.candidates(store,enrollment,endpoint.remote,approved)
                if extra:
                    for uid,ref in extra.items():
                        body["forwardCandidates"].pop(uid,None)
                        body["retryCandidates"].pop(uid,None)
                        if len(body["returnCandidates"])>=32: continue
                        body["returnCandidates"][uid]=ref
        proof=cap.signed("source_snapshot",body,endpoint.key)
    finally: store.close()
    endpoint.require_policy()
    if opening_trust is not None and trail.trust_view(endpoint.pins,os.environ)!=opening_trust:
        raise ValueError("v2 historical return intermediary trust changed")
    if v2.target_activation(endpoint.master,endpoint.scope)!=activation:
        raise ValueError("v2 source snapshot activation changed")
    tls.send(sock,{"snapshot":snapshot,"proof":proof},OFFER_BUNDLE_LIMIT)

class SnapshotEndpoint:
    """Bootstrap source publishes its own latest validated aquarium snapshot."""
    def __init__(self,master,identity_root,trust,network,policy_guard):
        self.master=Path(master);self.network=network;self.trust=trust;self.policy_guard=policy_guard
        self.server_ctx,local=tls.context(identity_root,trust,True)
        self.key,self.owner,pub=local
        if len(trust.pins)!=1 or self.owner in trust.pins: raise ValueError("v2 exact peer pin")
        self.remote=next(iter(trust.pins))
        self.pins={self.owner:pub,self.remote:bytes.fromhex(trust.pins[self.remote])}
        self.scope=Worlds(self.master).context()
        self.server_ctx.set_alpn_protocols([ALPN])
        self.publish_source_snapshot=True

    def require_policy(self):
        if not self.policy_guard(): raise ValueError("v2 sharing paused")

    def handle(self,sock):
        self.require_policy()
        owner,pub=self.trust.identify(sock.getpeercert(binary_form=True))
        if owner!=self.remote or pub!=self.pins[self.remote] or sock.selected_alpn_protocol()!=ALPN:
            raise ValueError("v2 snapshot TLS binding")
        request=tls.receive(sock,8192)
        from . import shared_escrow_recovery as recovery, shared_lifecycle_link as lifecycle
        if isinstance(request,dict) and request.get("kind")==lifecycle.REQUEST:
            return lifecycle.reply(self,sock,request)
        if isinstance(request,dict) and request.get("kind")==recovery.REQUEST:
            return recovery.reply(self,sock,request,"resident")
        historical=recovery.historical(self,request,"resident")
        if historical is not None: return tls.send(sock,historical,recovery.LIMIT)
        source_snapshot_reply(self,sock,request)

def fetch_source_snapshot(identity_root,trust,network,address,port,*,allow_forwards=False,return_hints=False,revisit_hints=False):
    import secrets
    import time
    from .shared_transfer_plan import hash_snapshot
    from .world_store import validate
    if type(revisit_hints) is not bool or (revisit_hints and not return_hints): raise ValueError("v2 revisit hint negotiation")
    if type(return_hints) is not bool or (return_hints and not allow_forwards):
        raise ValueError("v2 return hint negotiation")
    ctx,local=tls.context(identity_root,trust,False)
    key,owner,pub=local
    if len(trust.pins)!=1 or owner in trust.pins: raise ValueError("v2 exact peer pin")
    remote=next(iter(trust.pins))
    pins={owner:pub,remote:bytes.fromhex(trust.pins[remote])}
    ctx.set_alpn_protocols([ALPN])
    address=peer.private_endpoint(address,network)
    if type(port) is not int or not 1<=port<=65535: raise ValueError("v2 snapshot port")
    nonce=secrets.token_hex(32)
    with socket.create_connection((address,port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            identified,remote_pub=trust.identify(sock.getpeercert(binary_form=True))
            if identified!=remote or remote_pub!=pins[remote] or sock.selected_alpn_protocol()!=ALPN:
                raise ValueError("v2 snapshot TLS binding")
            request={"kind":"escrow_source_snapshot_v2","source":remote,"target":owner,"nonce":nonce}
            if allow_forwards: request["forward"]=True
            if return_hints: request["returns"]=True
            if revisit_hints: request["revisits"]=True
            tls.send(sock,request,2048)
            reply=tls.receive(sock,OFFER_BUNDLE_LIMIT)
    if set(reply)!={"snapshot","proof"}: raise ValueError("v2 source snapshot envelope")
    snapshot=reply["snapshot"]
    body=cap.verify("source_snapshot",reply["proof"],remote,pins)
    from .shared_contract import hex64
    fields={"version","source","target","nonce","activation","sourceScope","head","savedAt","digest"}
    if allow_forwards:
        fields.add("forwardCandidates")
        if "retryCandidates" in body: fields.add("retryCandidates")
    if return_hints: fields.add("returnCandidates")
    if (set(body)!=fields
            or type(body["version"]) is not int or body["version"]!=2 or body["source"]!=remote or body["target"]!=owner
            or body["nonce"]!=nonce or not hex64(body["sourceScope"])
            or body["head"]!=snapshot.get("snapshotId") or body["savedAt"]!=snapshot.get("savedAt")
            or body["digest"]!=hash_snapshot(snapshot["data"])
            or not 0<=time.time()-body["savedAt"]<=120):
        raise ValueError("v2 source snapshot proof binding or expiry")
    cap.validate_activation(body["activation"])
    validate(snapshot["data"])
    if allow_forwards:
        refs=body["forwardCandidates"]
        live={c["uuid"] for c in snapshot["data"]["world"]["creatures"]}
        if not isinstance(refs,dict) or len(refs)>32 or not set(refs)<=live:
            raise ValueError("v2 forward candidate budget")
        for uid,ref in refs.items():
            cap.generation({"id":"","source":remote,"target":owner,"forwardOf":ref})
            if ref["sourceScope"]!=body["sourceScope"]:
                raise ValueError("v2 forward snapshot source scope")
        retries=body.get("retryCandidates",{})
        if not isinstance(retries,dict) or len(retries)>32 or not set(retries)<=live or set(retries)&set(refs):
            raise ValueError("v2 retry candidate budget")
        for uid,ref in retries.items():
            cap.generation({"id":"","source":remote,"target":owner,"targetScope":ref["targetScope"],"retryOf":ref})
            if ref["sourceScope"]!=body["sourceScope"]: raise ValueError("v2 retry snapshot source scope")
        snapshot={**snapshot,"forwardCandidates":refs,"retryCandidates":retries}
        if return_hints:
            returns=body["returnCandidates"]
            if (not isinstance(returns,dict) or len(returns)>32 or not set(returns)<=live
                    or set(returns)&(set(refs)|set(retries))):
                raise ValueError("v2 return candidate budget")
            for uid,ref in returns.items():
                if cap.generation({"id":"","returnOf":ref})<1: raise ValueError("v2 return candidate generation")
                if "trail" in ref:
                    if not revisit_hints: raise ValueError("v2 unnegotiated historical return")
                    from . import shared_ownership_trail as trail
                    initial=trail.shape(ref)["legs"][0]["capsule"]["body"]
                    offered={"id":"","source":remote,"target":owner,"subject":uid,
                             "targetScope":initial["sourceScope"],"returnOf":ref}
                    if trail.verify(offered,pins)[2]!=body["sourceScope"]:
                        raise ValueError("v2 historical return source snapshot scope")
            snapshot["returnCandidates"]=returns
    return snapshot

class Endpoint:
    def __init__(self,master,identity_root,trust,offered,network,repo,*,confirmation):
        v2.confirm(confirmation)
        self.master=Path(master);self.repo=Path(repo);self.network=network
        self.trust=trust;self.confirmation=confirmation
        self.policy_guard=lambda:True
        self.bundle_provider=None
        self.publish_source_snapshot=False
        self.server_ctx,local=tls.context(identity_root,trust,True)
        self.client_ctx,other=tls.context(identity_root,trust,False)
        if local!=other: raise ValueError("v2 local TLS identity changed")
        self.key,self.owner,pub=local
        if len(trust.pins)!=1 or self.owner in trust.pins: raise ValueError("v2 exact peer pin")
        self.remote=next(iter(trust.pins))
        self.pins={self.owner:pub,self.remote:bytes.fromhex(trust.pins[self.remote])}
        self.offer=cap.read_offer(offered,self.pins);self.offered=offered
        if {self.offer["source"],self.offer["target"]}!={self.owner,self.remote}: raise ValueError("v2 offer peer")
        self.role="source" if self.owner==self.offer["source"] else "target"
        self.id=self.offer["id"]
        self.scope=Worlds(self.master).context()
        for ctx in (self.server_ctx,self.client_ctx): ctx.set_alpn_protocols([ALPN])
        self.state()

    def state(self,ack=None):
        worlds=Worlds(self.master);scope=worlds.context()
        if scope!=self.scope or worlds.transitioning(): raise ValueError("v2 delivery world activation changed")
        root=worlds.world_root(self.scope["worldId"])
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            body=v2.owner_scope(store,scope,self.key)
            if self.role=="target" and body["scope"]!=self.offer["targetScope"]: raise ValueError("v2 delivery target scope")
            row=v2.retained_kind(store.db,self.id)
            if self.role=="target" and row=="refusal":
                event=v2.existing(store.db,self.id,"refusal")
                if event["capsule"]["body"]["offer"]!=self.offered: raise ValueError("v2 refusal offer conflict")
                if ack is not None: raise ValueError("v2 refusal cannot accept receipt")
                proof=v2.verify_terminal_event(event)
                if worlds.context()!=scope or worlds.transitioning(): raise ValueError("v2 delivery world changed")
                return {"phase":"refused","capsule":None,"receipt":proof}
            event=v2.existing(store.db,self.id,"export" if self.role=="source" else "import")
            if event is None:
                if ack is not None: raise ValueError("v2 delivery missing export")
                cancelled=self.role=="source" and v2.cancelled_offer(root,body,self.offered,self.pins) is not None
                result={"phase":"cancelled" if cancelled else "waiting","capsule":None,"receipt":None}
            else:
                capsule=event["capsule"]
                payload,o=cap.read_capsule(capsule,self.pins)
                if payload["offer"]!=self.offered: raise ValueError("v2 delivery offer conflict")
                if self.role=="source":
                    if payload["sourceScope"]!=body["scope"]: raise ValueError("v2 delivery source scope")
                    refund=v2.existing(store.db,v2.refund_id(capsule),"refund")
                    if refund is not None:
                        if ack is not None: raise ValueError("v2 refunded export cannot accept receipt")
                        proof=v2.verify_terminal_event(refund)
                        if worlds.context()!=scope or worlds.transitioning(): raise ValueError("v2 delivery world changed")
                        return {"phase":"refunded","capsule":None,"receipt":proof}
                    name="v2-delivery-"+self.id+".json";path=v2.directory(root)/name
                    if ack is not None:
                        verify_receipt(ack,capsule,o,self.pins)
                        settlement.put_once(path.parent,name,ack)
                    receipt=settlement.private_read(path) if path.exists() or path.is_symlink() else None
                    if receipt is not None: verify_receipt(receipt,capsule,o,self.pins)
                    result={"phase":"delivered" if receipt else "in_transit","capsule":capsule,"receipt":receipt}
                else:
                    if ack is not None: raise ValueError("v2 target cannot acknowledge delivery")
                    receipt=verify_receipt(event["receipt"],capsule,o,self.pins)
                    result={"phase":"imported","capsule":None,"receipt":receipt}
        finally: store.close()
        if worlds.context()!=scope or worlds.transitioning(): raise ValueError("v2 delivery world changed")
        return result

    def authenticate(self,sock):
        owner,pub=self.trust.identify(sock.getpeercert(binary_form=True))
        if owner!=self.remote or pub!=self.pins[self.remote] or sock.selected_alpn_protocol()!=ALPN:
            raise ValueError("v2 delivery TLS binding")

    def request(self):
        return {"kind":"escrow_query_v2","id":self.id,"digest":cap.hash_value(self.offered)}

    def require_policy(self):
        if not self.policy_guard(): raise ValueError("v2 sharing paused")

    def handle(self,sock):
        self.require_policy()
        self.authenticate(sock)
        request=tls.receive(sock,8192)
        from . import shared_escrow_recovery as recovery, shared_lifecycle_link as lifecycle
        if isinstance(request,dict) and request.get("kind")==lifecycle.REQUEST:
            return lifecycle.reply(self,sock,request)
        if isinstance(request,dict) and request.get("kind")==recovery.REQUEST:
            return recovery.reply(self,sock,request,"resident")
        if isinstance(request,dict) and request.get("kind")=="escrow_source_snapshot_v2":
            if self.role!="source": raise ValueError("v2 snapshot publisher role")
            source_snapshot_reply(self,sock,request)
            return
        if request=={**self.request(),"kind":"escrow_refunded_v2"}:
            state=self.state()
            if self.role!="source" or state["phase"]!="refunded":
                raise ValueError("v2 refund not committed")
            proof=cap.signed("refunded",{"version":2,"id":self.id,"offerDigest":cap.hash_value(self.offered),
                "refusalDigest":cap.hash_value(state["receipt"])},self.key)
            self.require_policy()
            if Worlds(self.master).context()!=self.scope: raise ValueError("v2 refund scope changed")
            tls.send(sock,proof,4096)
            return
        if request=={**self.request(),"kind":"escrow_refused_v2"}:
            state=self.state()
            if self.role!="target" or state["phase"]!="refused":
                raise ValueError("v2 target refusal unavailable")
            self.require_policy()
            if Worlds(self.master).context()!=self.scope: raise ValueError("v2 refusal scope changed")
            tls.send(sock,state["receipt"],4096)
            return
        if request=={**self.request(),"kind":"escrow_cancelled_v2"}:
            if self.role!="source" or self.state()["phase"]!="cancelled":
                raise ValueError("v2 cancellation not terminal")
            worlds=Worlds(self.master)
            root=worlds.world_root(self.scope["worldId"])
            store=WorldStore(root,readonly=True)
            try:
                store.db.execute("BEGIN")
                enrollment=v2.owner_scope(store,self.scope,self.key)
                proof=v2.cancelled_offer(root,enrollment,self.offered,self.pins)
                if proof is None or v2.existing(store.db,self.id,"export") is not None:
                    raise ValueError("v2 cancellation evidence conflict")
            finally: store.close()
            self.require_policy()
            if Worlds(self.master).context()!=self.scope: raise ValueError("v2 cancellation scope changed")
            tls.send(sock,proof,4096)
            return
        if request=={**self.request(),"kind":"escrow_delivered_v2"}:
            if self.role!="source": raise ValueError("v2 delivery acknowledgement role")
            state=self.state()
            if state["phase"]!="delivered": raise ValueError("v2 delivery not acknowledged")
            proof=cap.signed("delivered",{"version":2,"id":self.id,"offerDigest":cap.hash_value(self.offered),
                "receiptDigest":cap.hash_value(state["receipt"])},self.key)
            self.require_policy()
            if Worlds(self.master).context()!=self.scope: raise ValueError("v2 delivery world activation changed")
            tls.send(sock,proof,4096)
            return
        if request=={"kind":"escrow_offer_recovery_v2","source":self.remote,"target":self.owner}:
            # Source may discover an expired invitation only to retain its
            # exact ID and prove cancellation or recover committed escrow.
            # This does not grant admission or expose a stale snapshot.
            if self.role!="target" or self.bundle_provider is None or self.state()["phase"]!="waiting":
                raise ValueError("v2 offer recovery unavailable")
            validate_bundle(self.bundle_provider(),self.offered,self.pins)
            self.require_policy()
            if Worlds(self.master).context()!=self.scope: raise ValueError("v2 recovery scope changed")
            tls.send(sock,self.offered,cap.LIMIT)
            return
        if request=={"kind":"escrow_offer_discovery_v2","source":self.remote,"target":self.owner}:
            import time
            if self.role!="target" or self.bundle_provider is None or self.state()["phase"]!="waiting":
                raise ValueError("v2 offer discovery unavailable")
            if time.time()>=self.offer["expiresAt"] or "targetActivation" not in self.offer or v2.target_activation(self.master,self.scope)!=self.offer["targetActivation"]:
                raise ValueError("v2 stale discovered offer")
            validate_bundle(self.bundle_provider(),self.offered,self.pins)
            self.require_policy()
            if v2.target_activation(self.master,self.scope)!=self.offer["targetActivation"]:
                raise ValueError("v2 offer discovery activation changed")
            tls.send(sock,self.offered,cap.LIMIT)
            return
        if request=={**self.request(),"kind":"escrow_bundle_v2"}:
            if self.role!="target" or self.bundle_provider is None or self.state()["phase"]!="waiting":
                raise ValueError("v2 offer bundle unavailable")
            import time
            if time.time()>=self.offer["expiresAt"] or "targetActivation" not in self.offer or v2.target_activation(self.master,self.scope)!=self.offer["targetActivation"]:
                raise ValueError("v2 stale offer bundle")
            bundle=self.bundle_provider()
            validate_bundle(bundle,self.offered,self.pins)
            self.require_policy()
            if v2.target_activation(self.master,self.scope)!=self.offer["targetActivation"]:
                raise ValueError("v2 offer bundle activation changed")
            tls.send(sock,bundle,OFFER_BUNDLE_LIMIT)
            return
        if isinstance(request,dict) and request.get("kind")=="escrow_admission_v2":
            from .shared_contract import hex64
            nonce=request.get("nonce")
            if (self.role!="target" or not hex64(nonce)
                    or request!={**self.request(),"kind":"escrow_admission_v2","nonce":nonce}
                    or self.state()["phase"]!="waiting"):
                raise ValueError("v2 admission request binding")
            activation=v2.target_activation(self.master,self.scope)
            if "targetActivation" in self.offer and activation!=self.offer["targetActivation"]:
                raise ValueError("v2 stale target activation")
            from . import shared_ownership_trail as trail
            witness_trust=trail.trust_view(self.pins) if trail.historical(self.offer) else None
            if witness_trust is not None: trail.require_current_trust(self.offer,witness_trust[0])
            if "targetActivation" in self.offer:
                worlds=Worlds(self.master)
                store=WorldStore(worlds.world_root(self.scope["worldId"]),readonly=True)
                try:
                    store.db.execute("BEGIN")
                    auth=v2.owner_scope(store,self.scope,self.key)
                    v2.receiver_admission(store,auth,self.offer,self.repo)
                finally: store.close()
            proof=cap.signed("admission",{"version":2,"id":self.id,"offerDigest":cap.hash_value(self.offered),
                    "nonce":nonce,"activation":activation},self.key)
            self.require_policy()
            if witness_trust is not None and trail.trust_view(self.pins)!=witness_trust:
                raise ValueError("v2 historical admission trust changed")
            if v2.target_activation(self.master,self.scope)!=activation:
                raise ValueError("v2 admission changed")
            tls.send(sock,proof,4096)
            return
        if request!=self.request():
            historical=recovery.historical(self,request,"resident")
            if historical is not None: return tls.send(sock,historical,recovery.LIMIT)
            raise ValueError("v2 delivery request binding")
        state=self.state()
        # Source serves only its committed escrow; target serves only its
        # committed receipt. Neither side exposes a world snapshot.
        payload=state["capsule"] if self.role=="source" else (state["receipt"] if state["phase"]=="imported" else None)
        self.require_policy()
        if Worlds(self.master).context()!=self.scope: raise ValueError("v2 delivery world activation changed")
        tls.send(sock,{**self.request(),"kind":"escrow_result_v2","payload":payload},LIMIT)

    def probe_admission(self,address,port):
        """Fresh authenticated target authority; not a delivery or debit."""
        import secrets
        import time
        if self.role!="source" or self.state()["phase"]!="waiting" or time.time()>=self.offer["expiresAt"]:
            raise ValueError("v2 admission source unavailable")
        self.require_policy()
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("v2 delivery port")
        nonce=secrets.token_hex(32)
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                self.require_policy()
                tls.send(sock,{**self.request(),"kind":"escrow_admission_v2","nonce":nonce},2048)
                proof=tls.receive(sock,4096)
        self.require_policy()
        if Worlds(self.master).context()!=self.scope: raise ValueError("v2 delivery world activation changed")
        cap.verify_admission(proof,self.offered,self.pins,nonce)
        return proof

    def confirm_refunded(self,address,port):
        state=self.state()
        if self.role!="target" or state["phase"]!="refused": raise ValueError("v2 refund confirmation unavailable")
        self.require_policy()
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("v2 refund port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                self.require_policy()
                tls.send(sock,{**self.request(),"kind":"escrow_refunded_v2"},2048)
                proof=tls.receive(sock,4096)
        expected={"version":2,"id":self.id,"offerDigest":cap.hash_value(self.offered),
                  "refusalDigest":cap.hash_value(state["receipt"])}
        if cap.verify("refunded",proof,self.remote,self.pins)!=expected: raise ValueError("v2 refunded proof binding")
        self.require_policy()
        if self.state()!=state: raise ValueError("v2 refund target changed")
        return proof

    def fetch_refusal(self,address,port):
        """Retrieve exact committed refusal for explicit owner-local refund."""
        state=self.state()
        if self.role!="source" or state["phase"]!="in_transit":
            raise ValueError("v2 refund source unavailable")
        self.require_policy()
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("v2 refusal port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                tls.send(sock,{**self.request(),"kind":"escrow_refused_v2"},2048)
                proof=tls.receive(sock,4096)
        self.require_policy()
        if self.state()!=state: raise ValueError("v2 refund source changed")
        return cap.verify_refusal(state["capsule"],proof,self.pins)

    def confirm_cancelled(self,address,port):
        """Obtain signed, durable source no-debit refusal; not a timeout guess."""
        from .shared_contract import hex64
        if self.role!="target" or self.state()["phase"]!="waiting":
            raise ValueError("v2 cancellation confirmation unavailable")
        self.require_policy()
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("v2 delivery port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                self.require_policy()
                # The original signed offer authenticates historical
                # cancellation ownership even when the donor has rotated.
                tls.send(sock,{**self.request(),"kind":"escrow_cancelled_v2","offer":self.offered},8192)
                proof=tls.receive(sock,4096)
        body=cap.verify("cancelled_before_debit",proof,self.remote,self.pins)
        if (not isinstance(body,dict) or set(body)!={"version","id","offerDigest","sourceScope"}
                or type(body["version"]) is not int or body["version"]!=2 or body["id"]!=self.id
                or body["offerDigest"]!=cap.hash_value(self.offered) or not hex64(body["sourceScope"])):
            raise ValueError("v2 cancelled proof binding")
        self.require_policy()
        if self.state()["phase"]!="waiting": raise ValueError("v2 cancellation target changed")
        return proof

    def confirm_delivered(self,address,port):
        """Target verifies the source has durably retained the exact receipt."""
        state=self.state()
        if self.role!="target" or state["phase"]!="imported":
            raise ValueError("v2 delivery confirmation unavailable")
        self.require_policy()
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("v2 delivery port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                self.require_policy()
                tls.send(sock,{**self.request(),"kind":"escrow_delivered_v2"},2048)
                proof=tls.receive(sock,4096)
        expected={"version":2,"id":self.id,"offerDigest":cap.hash_value(self.offered),
                  "receiptDigest":cap.hash_value(state["receipt"])}
        if cap.verify("delivered",proof,self.remote,self.pins)!=expected:
            raise ValueError("v2 delivered proof binding")
        self.require_policy()
        if Worlds(self.master).context()!=self.scope: raise ValueError("v2 delivery world activation changed")
        return proof

    def fetch_bundle(self,address,port):
        import time
        if self.role!="source" or self.state()["phase"]!="waiting" or time.time()>=self.offer["expiresAt"] or "targetActivation" not in self.offer:
            raise ValueError("v2 offer bundle source unavailable")
        self.require_policy()
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("v2 delivery port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                self.require_policy()
                tls.send(sock,{**self.request(),"kind":"escrow_bundle_v2"},2048)
                bundle=tls.receive(sock,OFFER_BUNDLE_LIMIT)
        self.require_policy()
        if Worlds(self.master).context()!=self.scope: raise ValueError("v2 delivery world activation changed")
        validate_bundle(bundle,self.offered,self.pins)
        return bundle

    def pull(self,address,port):
        self.require_policy()
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("v2 delivery port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock)
                self.require_policy()
                tls.send(sock,self.request(),2048)
                result=tls.receive(sock,LIMIT)
        if set(result)!={"kind","id","digest","payload"} or result["kind"]!="escrow_result_v2" or result["id"]!=self.id or result["digest"]!=cap.hash_value(self.offered):
            raise ValueError("v2 delivery response binding")
        return result["payload"]

    def tick(self,address=None,port=None,*,now=None,frame_runtime=None,refuse_expired=False):
        state=self.state()
        if not self.policy_guard(): return state
        if address is None or state["phase"] in ("delivered","imported","cancelled","refused","refunded") or (self.role=="source" and state["phase"]=="waiting"):
            return state
        try: payload=self.pull(address,port)
        except (OSError,EOFError): return state
        if payload is None: return state
        self.require_policy()
        if Worlds(self.master).context()!=self.scope: raise ValueError("v2 delivery world activation changed")
        if self.role=="source":
            return self.state(ack=payload)
        body,o=cap.read_capsule(payload,self.pins)
        if body["offer"]!=self.offered: raise ValueError("v2 delivery capsule mismatch")
        if frame_runtime is not None:
            import time
            from .shared_v2_frame import enqueue
            # Explicit target-local policy. An expiry alone does not restore
            # anything at the source; the refusal must first commit in the
            # target journal at its frame boundary for this exact generation.
            expired=refuse_expired and time.time()>=o["expiresAt"]
            enqueue(Path(frame_runtime),{"kind":"refuse" if expired else "import","capsule":payload})
            return state
        # Only local explicit tick is authorized to credit. Busy engine or
        # unsuitable current environment can be retried without a debit.
        v2.import_resident(self.master,self.key,self.pins,payload,self.repo,confirmation=self.confirmation,now=now)
        return self.state()
