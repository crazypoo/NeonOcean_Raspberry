"""Pinned TLS delivery for an explicitly provisioned resource offer.

The listener serves only a local admission challenge or a committed journal
proof. The local worker queues requests; only the active engine frame may
commit an ecological mutation. No snapshots, remote writes, or timeout refunds.
"""
import secrets
import socket
import time
from pathlib import Path
from . import shared_resource_v2 as resource, shared_resource_journal as journal
from . import shared_v2_capsule as cap, shared_v2_store as v2, shared_v2_frame as frame
from . import shared_tls as tls, shared_peer as peer, shared_control
from .worlds import Worlds
from .world_store import WorldStore

ALPN="neonocean-resource-v2"
LIMIT=cap.LIMIT+4096


def stock_summary(endpoint,nonce):
    """Minimal signed stock inventory, no residents or full snapshot."""
    from . import shared_runtime, shared_stock_plan as stock, shared_contract as wire
    endpoint.require_policy()
    if not wire.hex64(nonce): raise ValueError("resource inventory nonce")
    worlds=Worlds(endpoint.master)
    root=worlds.world_root(endpoint.scope["worldId"])
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,endpoint.scope,endpoint.key)
        snapshot=store.load()
        stamp=time.time()
        _,desc=shared_runtime.project(snapshot,endpoint.repo,stamp)
        stock.reconcile(snapshot["data"])
        count,pending=v2.resource_capacity(v2.events(store.db,verify_resources=False),store.db)
        # Do not induce a target to publish an invitation if the donor
        # cannot retain both its debit and eventual terminal event.
        if count+pending+2>v2.MAX_RESOURCE_EVENTS or pending>=v2.MAX_RESOURCE_PENDING:
            raise ValueError("resource donor history capacity")
        body={"version":2,"source":endpoint.owner,"target":endpoint.remote,
            "nonce":nonce,"sourceScope":auth["scope"],"descriptor":desc,
            "stocks":{k:stock.number(snapshot["data"]["balance"]["stocks"][k],stock.LIMIT) for k in stock.TRANSPORT}}
        side=getattr(endpoint,"boundary_source_index",None)
        if side is not None:
            from . import shared_resource_auto
            body["boundary"]=shared_resource_auto.boundary_inventory(snapshot["data"],side,recipient=endpoint.remote,now=stamp)
        result=cap.signed("resource-v2-inventory",body,endpoint.key)
    finally: store.close()
    endpoint.require_policy()
    return result


class InventoryEndpoint:
    """Bootstrap donor listener while no resource invitation has arrived."""
    def __init__(self,master,identity_root,trust,network,repo,policy_guard):
        self.master=Path(master);self.repo=Path(repo);self.network=network
        self.trust=trust;self.policy_guard=policy_guard
        self.server_ctx,local=tls.context(identity_root,trust,True)
        self.key,self.owner,pub=local
        if len(trust.pins)!=1 or self.owner in trust.pins: raise ValueError("resource inventory peer pin")
        self.remote=next(iter(trust.pins))
        self.pins={self.owner:pub,self.remote:bytes.fromhex(trust.pins[self.remote])}
        self.scope=Worlds(self.master).context()
        self.server_ctx.set_alpn_protocols([ALPN])
    def require_policy(self):
        worlds=Worlds(self.master)
        if not self.policy_guard() or worlds.transitioning() or worlds.context()!=self.scope:
            raise ValueError("resource inventory policy changed")
    def handle(self,sock):
        self.require_policy()
        owner,pub=self.trust.identify(sock.getpeercert(binary_form=True))
        if owner!=self.remote or pub!=self.pins[self.remote] or sock.selected_alpn_protocol()!=ALPN:
            raise ValueError("resource inventory TLS binding")
        req=tls.receive(sock,2048)
        from . import shared_escrow_recovery as recovery
        if isinstance(req,dict) and req.get("kind")==recovery.REQUEST:
            return recovery.reply(self,sock,req,"resource")
        historical=recovery.historical(self,req,"resource")
        if historical is not None: return tls.send(sock,historical,recovery.LIMIT)
        if not isinstance(req,dict) or req!={"kind":"resource_stock_inventory_v2","source":self.owner,"target":self.remote,"nonce":req.get("nonce")}:
            raise ValueError("resource inventory request")
        tls.send(sock,stock_summary(self,req["nonce"]),LIMIT)


class Endpoint:
    def __init__(self,master,identity_root,trust,offered,network,repo,*,confirmation,policy_guard):
        v2.confirm(confirmation)
        self.master=Path(master);self.repo=Path(repo);self.network=network
        self.trust=trust;self.policy_guard=policy_guard
        self.server_ctx,local=tls.context(identity_root,trust,True)
        self.client_ctx,other=tls.context(identity_root,trust,False)
        if local!=other: raise ValueError("resource link TLS identity changed")
        self.key,self.owner,pub=local
        if len(trust.pins)!=1 or self.owner in trust.pins: raise ValueError("resource link exact peer pin")
        self.remote=next(iter(trust.pins))
        self.pins={self.owner:pub,self.remote:bytes.fromhex(trust.pins[self.remote])}
        self.offered=offered;self.offer=resource.read_offer(offered,self.pins)
        if {self.offer["source"],self.offer["target"]}!={self.owner,self.remote}:
            raise ValueError("resource link offer peer")
        self.id=self.offer["id"]
        self.role="source" if self.owner==self.offer["source"] else "target"
        self.scope=Worlds(self.master).context()
        for ctx in (self.server_ctx,self.client_ctx): ctx.set_alpn_protocols([ALPN])
        self.state()

    def require_policy(self):
        worlds=Worlds(self.master)
        if not self.policy_guard() or worlds.context()!=self.scope or worlds.transitioning():
            raise ValueError("resource link policy or activation changed")

    def authenticate(self,sock):
        owner,pub=self.trust.identify(sock.getpeercert(binary_form=True))
        if owner!=self.remote or pub!=self.pins[self.remote] or sock.selected_alpn_protocol()!=ALPN:
            raise ValueError("resource link TLS binding")

    def state(self,*,admission=False,nonce=None):
        self.require_policy()
        worlds=Worlds(self.master);root=worlds.world_root(self.scope["worldId"])
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.owner_scope(store,self.scope,self.key)
            if auth["scope"]!=self.offer[self.role+"Scope"]:
                raise ValueError("resource link enrolled scope")
            kind="resource_debit" if self.role=="source" else "resource_credit"
            row=journal.existing(store.db,kind,self.id)
            if row is not None:
                if row["debit"]["body"]["offer"]!=self.offered or row["pins"]!={k:v.hex() for k,v in self.pins.items()}:
                    raise ValueError("resource link retained offer conflict")
            terminal=journal.existing(store.db,"resource_cancel" if self.role=="source" else "resource_refuse",self.id)
            if terminal is not None:
                retained=terminal["debit"] if self.role=="source" else terminal["debit"]["body"]["offer"]
                if retained!=self.offered or terminal["pins"]!={k:v.hex() for k,v in self.pins.items()}:
                    raise ValueError("resource terminal offer conflict")
            if admission:
                if self.role!="target" or row is not None or terminal is not None:
                    raise ValueError("resource link admission already consumed")
                activation=v2.target_activation(self.master,self.scope)
                now=time.time()
                snapshot=store.load()
                count,pending=v2.resource_capacity(v2.events(store.db,verify_resources=False),store.db)
                if count+pending>=v2.MAX_RESOURCE_EVENTS:
                    raise ValueError("resource target history capacity")
                resource.current(snapshot,self.repo,self.offer,now)
                resource.check_auto_policy(snapshot["data"],self.offer,"admission")
                resource.candidate(snapshot["data"],self.offer,"credit")
                result=resource.admission(self.offered,self.key,self.pins,activation,nonce,now=now)
            elif terminal is not None:
                result={"phase":"cancelled" if self.role=="source" else "refused",
                        "debit":None if self.role=="source" else terminal["debit"],"receipt":terminal["receipt"]}
            elif row is None:
                result={"phase":"waiting","debit":None,"receipt":None}
            elif self.role=="target":
                result={"phase":"credited","debit":row["debit"],"receipt":row["receipt"]}
            else:
                settled=journal.existing(store.db,"resource_settle",self.id)
                refunded=journal.existing(store.db,"resource_refund",self.id)
                result={"phase":"settled" if settled is not None else ("refunded" if refunded is not None else "in_transit"),
                        "debit":row["debit"],"receipt":settled["receipt"] if settled else (refunded["receipt"] if refunded else None)}
        finally: store.close()
        self.require_policy()
        if admission and v2.target_activation(self.master,self.scope)!=activation:
            raise ValueError("resource link admission changed")
        return result

    def candidate_available(self,direction):
        """Read-only preflight avoids repeatedly sending a known-invalid frame.
        The engine still recomputes all checks against the actual commit head.
        """
        self.require_policy()
        worlds=Worlds(self.master)
        store=WorldStore(worlds.world_root(self.scope["worldId"]),readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.owner_scope(store,self.scope,self.key)
            if auth["scope"]!=self.offer[self.role+"Scope"]: raise ValueError("resource preflight scope")
            snap=store.load()
            resource.current(snap,self.repo,self.offer,time.time())
            resource.candidate(snap["data"],self.offer,direction)
            return True
        except (ValueError,KeyError): return False
        finally: store.close()

    def request(self,kind):
        return {"kind":kind,"id":self.id,"offerDigest":cap.hash_value(self.offered)}

    def handle(self,sock):
        self.require_policy();self.authenticate(sock)
        req=tls.receive(sock,2048)
        from . import shared_escrow_recovery as recovery
        if isinstance(req,dict) and req.get("kind")==recovery.REQUEST:
            return recovery.reply(self,sock,req,"resource")
        if isinstance(req,dict) and req=={"kind":"resource_stock_inventory_v2","source":self.owner,"target":self.remote,"nonce":req.get("nonce")}:
            if self.role!="source" or not getattr(self,"publish_inventory",False): raise ValueError("resource inventory disabled")
            reply=stock_summary(self,req["nonce"])
        elif req==self.request("resource_cancelled_v2"):
            state=self.state()
            if self.role!="source" or state["phase"]!="cancelled": raise ValueError("resource cancellation unavailable")
            reply=state["receipt"]
        elif req==self.request("resource_refunded_v2"):
            state=self.state()
            if self.role!="source" or state["phase"]!="refunded": raise ValueError("resource refund unavailable")
            reply=state["receipt"]
        elif req==self.request("resource_settled_v2"):
            state=self.state()
            if self.role!="source" or state["phase"]!="settled": raise ValueError("resource settlement unavailable")
            reply=cap.signed("resource-v2-settled",{"version":2,"id":self.id,"offerDigest":cap.hash_value(self.offered),
                "receiptDigest":cap.hash_value(state["receipt"])},self.key)
        elif req=={"kind":"resource_offer_discovery_v2","source":self.remote,"target":self.owner}:
            # Expired invitations may still identify committed escrow. The
            # donor checks expiry before debit; discovery is not admission.
            if self.role!="target": raise ValueError("resource link discovery role")
            self.state()
            reply=self.offered
        elif req==self.request("resource_query_v2"):
            state=self.state()
            # A refunded donor no longer offers its debit as deliverable.
            # Match the archived listener's historical query semantics.
            payload=(None if state["phase"]=="refunded" else state["debit"]) if self.role=="source" else state["receipt"]
            reply={**self.request("resource_result_v2"),"payload":payload}
        elif isinstance(req,dict) and req=={**self.request("resource_admission_v2"),"nonce":req.get("nonce")}:
            reply=self.state(admission=True,nonce=req["nonce"])
        else:
            reply=recovery.historical(self,req,"resource")
            if reply is None: raise ValueError("resource link request binding")
        self.require_policy()
        tls.send(sock,reply,LIMIT)

    def pull(self,address,port,request):
        self.require_policy()
        address=peer.private_endpoint(address,self.network)
        if type(port) is not int or not 1<=port<=65535: raise ValueError("resource link port")
        with socket.create_connection((address,port),timeout=3) as raw:
            with self.client_ctx.wrap_socket(raw,server_hostname=None) as sock:
                self.authenticate(sock);self.require_policy()
                tls.send(sock,request,2048)
                result=tls.receive(sock,LIMIT)
        self.require_policy()
        return result

    def probe_admission(self,address,port):
        if self.role!="source" or self.state()["phase"]!="waiting":
            raise ValueError("resource link source admission unavailable")
        nonce=secrets.token_hex(32)
        proof=self.pull(address,port,{**self.request("resource_admission_v2"),"nonce":nonce})
        resource.verify_admission(proof,self.offered,self.pins,nonce)
        return proof

    def confirm_cancelled(self,address,port):
        if self.role!="target" or self.state()["phase"]!="waiting": raise ValueError("resource target cancellation unavailable")
        proof=self.pull(address,port,self.request("resource_cancelled_v2"))
        resource.read_cancel(self.offered,proof,self.pins)
        if self.state()["phase"]!="waiting": raise ValueError("resource target changed")
        return proof

    def confirm_refunded(self,address,port):
        state=self.state()
        if self.role!="target" or state["phase"]!="refused": raise ValueError("resource target refusal unavailable")
        proof=self.pull(address,port,self.request("resource_refunded_v2"))
        resource.read_refund(state["debit"],proof,self.pins)
        if proof["refusal"]!=state["receipt"] or self.state()!=state: raise ValueError("resource refund confirmation mismatch")
        return proof

    def confirm_settled(self,address,port):
        state=self.state()
        if self.role!="target" or state["phase"]!="credited": raise ValueError("resource target not credited")
        proof=self.pull(address,port,self.request("resource_settled_v2"))
        expected={"version":2,"id":self.id,"offerDigest":cap.hash_value(self.offered),"receiptDigest":cap.hash_value(state["receipt"])}
        if cap.verify("resource-v2-settled",proof,self.remote,self.pins)!=expected or self.state()!=state:
            raise ValueError("resource settlement confirmation binding")
        return proof

    def fetch(self,address,port):
        result=self.pull(address,port,self.request("resource_query_v2"))
        if not isinstance(result,dict) or result!={**self.request("resource_result_v2"),"payload":result.get("payload")}:
            raise ValueError("resource link result binding")
        return result["payload"]


def tick(endpoint,address,port,runtime):
    """One local scheduling step, with a single bounded frame mailbox."""
    runtime=Path(runtime);mailbox=runtime/"v2-frame-request.json"
    lease=runtime/frame.EXPORT_LEASE
    endpoint.require_policy()
    state=endpoint.state();phase=state["phase"]
    if endpoint.role=="source" and phase=="waiting":
        if endpoint.offer.get("autoBoundary") and getattr(endpoint,"boundary_source_index",None)!=endpoint.offer["sourceIndex"]:
            raise ValueError("resource automatic donor boundary not authorized")
        if time.time()>=endpoint.offer["expiresAt"]:
            lease.unlink(missing_ok=True)
            if mailbox.exists(): return False
            endpoint.require_policy()
            return frame.enqueue(runtime,{"kind":"resource_cancel","offer":endpoint.offered})
        control=shared_control.read(endpoint.master)
        if control["paused"]: return False
        if not frame.dynamic_peer_available(runtime,endpoint.offered,endpoint.scope,control["revision"],"resource"):
            lease.unlink(missing_ok=True)
            return False
        if mailbox.exists():
            pending=frame.read_private(mailbox,frame.REQUEST_LIMIT)
            if pending!={"kind":"resource_debit","offer":endpoint.offered}: return False
        if not endpoint.candidate_available("debit"):
            lease.unlink(missing_ok=True)
            return False
        proof=endpoint.probe_admission(address,port)
        endpoint.require_policy()
        if shared_control.read(endpoint.master)!=control: return False
        frame.publish_export_lease(runtime,endpoint.offered,endpoint.scope,control["revision"],proof=proof,pins=endpoint.pins)
        if mailbox.exists(): return False
        return frame.enqueue(runtime,{"kind":"resource_debit","offer":endpoint.offered})
    lease.unlink(missing_ok=True)
    if mailbox.exists() or phase in ("credited","settled","cancelled","refused","refunded"): return False
    proof=endpoint.fetch(address,port)
    if proof is None: return False
    if endpoint.role=="target" and phase=="waiting":
        _,offer=resource.read_debit(proof,endpoint.pins)
        if proof["body"]["offer"]!=endpoint.offered or offer!=endpoint.offer:
            raise ValueError("resource link debit offer mismatch")
        refuse_enabled=resource.is_automatic(offer) or getattr(endpoint,"refuse_expired",False)
        if endpoint.candidate_available("credit"):
            request={"kind":"resource_credit","debit":proof}
        elif refuse_enabled and time.time()>=offer["expiresAt"]+resource.REFUSAL_GRACE:
            request={"kind":"resource_refuse","debit":proof}
        else: return False
    elif endpoint.role=="source" and phase=="in_transit":
        try:
            resource.read_credit(state["debit"],proof,endpoint.pins)
        except ValueError:
            resource.read_refusal(state["debit"],proof,endpoint.pins)
            if not endpoint.candidate_available("refund"): return False
            request={"kind":"resource_refund","debit":state["debit"],"refusal":proof}
        else:
            request={"kind":"resource_settle","debit":state["debit"],"receipt":proof}
    else: return False
    endpoint.require_policy()
    if endpoint.state()!=state: return False
    return frame.enqueue(runtime,request)


def discover(identity_root,trust,network,address,port):
    """Read one target-published signed offer via the pinned resource ALPN."""
    ctx,local=tls.context(identity_root,trust,False)
    _,owner,pub=local
    if len(trust.pins)!=1 or owner in trust.pins: raise ValueError("resource discovery peer pin")
    remote=next(iter(trust.pins))
    pins={owner:pub,remote:bytes.fromhex(trust.pins[remote])}
    ctx.set_alpn_protocols([ALPN])
    address=peer.private_endpoint(address,network)
    if type(port) is not int or not 1<=port<=65535: raise ValueError("resource discovery port")
    with socket.create_connection((address,port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            identity,remote_pub=trust.identify(sock.getpeercert(binary_form=True))
            if identity!=remote or remote_pub!=pins[remote] or sock.selected_alpn_protocol()!=ALPN:
                raise ValueError("resource discovery TLS binding")
            tls.send(sock,{"kind":"resource_offer_discovery_v2","source":owner,"target":remote},2048)
            offered=tls.receive(sock,LIMIT)
    b=resource.read_offer(offered,pins)
    if (b["source"],b["target"])!=(owner,remote):
        raise ValueError("resource discovered offer role")
    return offered


def fetch_inventory(identity_root,trust,network,address,port):
    from . import shared_stock_plan as stock, shared_contract as wire
    from .shared_session import descriptor
    ctx,local=tls.context(identity_root,trust,False)
    _,owner,pub=local
    if len(trust.pins)!=1 or owner in trust.pins: raise ValueError("resource inventory peer pin")
    remote=next(iter(trust.pins));pins={owner:pub,remote:bytes.fromhex(trust.pins[remote])}
    ctx.set_alpn_protocols([ALPN]);address=peer.private_endpoint(address,network)
    if type(port) is not int or not 1<=port<=65535: raise ValueError("resource inventory port")
    nonce=secrets.token_hex(32)
    with socket.create_connection((address,port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            identity,remote_pub=trust.identify(sock.getpeercert(binary_form=True))
            if identity!=remote or remote_pub!=pins[remote] or sock.selected_alpn_protocol()!=ALPN:
                raise ValueError("resource inventory TLS binding")
            tls.send(sock,{"kind":"resource_stock_inventory_v2","source":remote,"target":owner,"nonce":nonce},2048)
            proof=tls.receive(sock,LIMIT)
    b=cap.verify("resource-v2-inventory",proof,remote,pins)
    fields={"version","source","target","nonce","sourceScope","descriptor","stocks"}
    if (set(b) not in (fields,fields|{"boundary"}) or type(b["version"]) is not int or b["version"]!=2
            or (b["source"],b["target"],b["nonce"])!=(remote,owner,nonce) or not wire.hex64(b["sourceScope"])
            or descriptor(b["descriptor"])!=b["descriptor"] or set(b["stocks"])!=set(stock.TRANSPORT)):
        raise ValueError("resource inventory proof binding")
    for value in b["stocks"].values(): stock.number(value,stock.LIMIT)
    if "boundary" in b:
        from . import shared_resource_auto
        shared_resource_auto.validate_boundary(b["boundary"],b["boundary"]["sourceIndex"])
    return b
