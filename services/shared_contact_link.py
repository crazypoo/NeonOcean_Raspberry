"""Pinned owner-to-owner contact delivery; never writes a remote world.

Only the local frame mailbox can initiate an attempt, resolve a hit/miss,
or acknowledge a committed receipt. Network operations do not hold control,
term, or SQLite writer locks.
"""
import os
import secrets
import socket
import time
from pathlib import Path
from threading import Lock
from . import shared_contact as contact, shared_v2_store as v2, shared_v2_frame as frame
from . import shared_control as control, shared_tls as tls, shared_contract as wire
from . import shared_identity as keys, shared_boundary_encounter as boundary
from .worlds import Worlds
from .world_store import WorldStore

ALPN="neonocean-contact-v1"
ALPN_V2="neonocean-contact-v2"
ALPN_V3="neonocean-contact-v3"
ALPN_V4="neonocean-contact-v4"
ALPN_CAPTURE="neonocean-contact-native-capture-v1"
ALPN_GROUP="neonocean-contact-group-v1"
ALPN_GROUP_VIEW="neonocean-contact-group-view-v1"
ALPN_GROUP_DECISION="neonocean-contact-group-decision-v1"
ALPN_COOPERATIVE="neonocean-cooperative-approval-v1"
PROTOCOLS=(ALPN_GROUP_DECISION,ALPN_GROUP_VIEW,ALPN_GROUP,ALPN_CAPTURE,ALPN_V4,ALPN_V3,ALPN_V2,ALPN)
SERVER_PROTOCOLS=(*PROTOCOLS,ALPN_COOPERATIVE)
LIMIT=16384

class Context:
    def __init__(self,master,scope,policy,repo,runtime,frame_config,delivery,epoch):
        self.master=Path(master);self.scope=dict(scope);self.policy=Path(policy);self.repo=Path(repo)
        self.runtime=Path(runtime);self.frame_config=Path(frame_config);self.delivery=Path(delivery)
        self.epoch=epoch
        self.cold_cursors={};self.recovery_turns={}
        self.execution_cursors={};self.execution_turns={}
        self.cooperative_cursors={};self.cooperative_turns={};self.counter_cursors={};self.counter_turns={}
        from .shared_group_view import Cache
        self.group_views=Cache();self.group_turns={}
        self.cooperative_lock=Lock();self.cooperative_routes={};self.cooperative_proposals={};self.cooperative_active=None
        self.env={"NEONOCEAN_SHARED_POLICY":str(self.policy),"NEONOCEAN_SHARED_V2_DELIVERY_CONFIG":str(self.delivery),
                  "NEONOCEAN_SHARED_MEMBERSHIP_EPOCH":epoch}
    def root(self,key,remote,guard):
        if not guard(): raise ValueError("contact policy")
        worlds=Worlds(self.master)
        if worlds.transitioning() or worlds.context()!=self.scope: raise ValueError("contact activation")
        root=worlds.world_root(self.scope["worldId"])
        cfg=frame.read_config(self.frame_config)
        if cfg["worldRoot"]!=str(root.resolve()) or keys.device(cfg["identityRoot"])[0]!=key:
            raise ValueError("contact frame binding")
        if not frame.policy_allowed(self.frame_config,self.env,peer=remote): raise ValueError("contact peer policy")
        return root
    def authority(self,key,owner,remote,guard):
        self.root(key,remote,guard)
        rev=control.read(self.master)["revision"]
        allowed,fence=frame.dynamic_peer_admission(self.runtime,{"body":{"source":owner,"target":remote}},
            self.scope,rev,"resident",self.env,identity_root=Path(key).parent)
        return allowed and fence is not None
    def group_round(self,key,owner,remote,guard):
        from . import shared_term_journal as journal, shared_group_view as view
        from .shared_auto import read_policy
        if not self.authority(key,owner,remote,guard): return None,None
        policy,_,_=read_policy(self.policy)
        approved=tls.Trust(policy["certificates"])
        pins={owner:keys.public_key(key),**{p:bytes.fromhex(v) for p,v in approved.pins.items()}}
        record=journal.read(Path(key).parent,owner,pins)
        if record is None or record.get("membershipEpoch")!=self.epoch or remote not in record["generations"] or not journal.active_hold(Path(key).parent,owner,record):
            return None,None
        return view.round_id(record),pins
    def group_observation(self,key,owner,remote,nonce,guard):
        from . import shared_group_view as view
        rv,pins=self.group_round(key,owner,remote,guard)
        if rv is None: return None,None,None
        store=WorldStore(self.root(key,remote,guard),readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.owner_scope(store,self.scope,key);snap=store.load()
            stamp=time.time()
            _,desc=contact.runtime.project(snap,self.repo,stamp)
            proof=view.issue(store,snap,auth,key,pins,rv,remote,nonce,stamp)
        finally: store.close()
        fresh,_=self.group_round(key,owner,remote,guard)
        if fresh!=rv: return None,None,None
        return proof,rv,pins
    def queue(self,key,remote,request,guard):
        with control.transaction_admission(self.master,self.policy) as admitted:
            if not admitted or not guard(): return False
            self.root(key,remote,guard)
            return frame.enqueue(self.runtime,request)

def cooperative_approval(context,key,owner,remote,plan,coordinator_vote,guard):
    """Read-only local approval of a target-coordinated encounter plan.

    The existing live term and facing-neighbor fence still apply. A
    certificate is evidence only; no network request can execute a strike.
    """
    from . import shared_group_decision as decision
    scopes=decision.validate_plan(plan)
    if plan["target"]["owner"]!=remote or owner not in scopes or owner==remote:
        raise ValueError("cooperative coordinator or participant identity")
    rv,pins=context.group_round(key,owner,remote,guard)
    if rv is None or rv!=plan["round"] or not set(scopes)<=set(pins):
        raise ValueError("cooperative current topology unavailable")
    stamp=time.time()
    decision.read_approval(plan,remote,coordinator_vote,pins,stamp)
    store=WorldStore(context.root(key,remote,guard),readonly=True)
    try:
        store.db.execute("BEGIN")
        v2.owner_scope(store,context.scope,key)
        proof=decision.approve_plan(store,key,pins,plan,rv,stamp)
    finally: store.close()
    fresh,fresh_pins=context.group_round(key,owner,remote,guard)
    if fresh!=rv or fresh_pins!=pins:
        raise ValueError("cooperative topology or trust changed")
    decision.read_approval(plan,owner,proof,pins,time.time())
    return proof


def request_cooperative_approval(context,identity_root,trust,network,address,port,expected_peer,
                                 plan,coordinator_vote,guard):
    """One bounded pinned-TLS exchange; callable by the future coordinator."""
    from .shared_peer import private_endpoint
    from . import shared_group_decision as decision
    scopes=decision.validate_plan(plan)
    if not guard() or type(port) is not int or not 1<=port<=65535 or expected_peer not in scopes:
        raise ValueError("cooperative approval route")
    ctx,local=tls.context(identity_root,trust,False)
    key,owner,pub=local
    if plan["target"]["owner"]!=owner or expected_peer==owner:
        raise ValueError("cooperative approval coordinator")
    rv,pins=context.group_round(key,owner,expected_peer,guard)
    if rv!=plan["round"] or pins is None or not set(scopes)<=set(pins):
        raise ValueError("cooperative current topology unavailable")
    decision.read_approval(plan,owner,coordinator_vote,pins,time.time())
    ctx.set_alpn_protocols([ALPN_COOPERATIVE])
    nonce=secrets.token_hex(32)
    with socket.create_connection((private_endpoint(address,network),port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            remote,remote_pub=trust.identify(sock.getpeercert(binary_form=True))
            if remote!=expected_peer or pins.get(remote)!=remote_pub or sock.selected_alpn_protocol()!=ALPN_COOPERATIVE:
                raise ValueError("cooperative peer negotiation")
            context.root(key,remote,guard)
            tls.send(sock,{"kind":"cooperative_approval","nonce":nonce,"plan":plan,
                           "coordinatorVote":coordinator_vote},LIMIT)
            response=tls.receive(sock,LIMIT)
            if set(response)!={"kind","nonce","vote"} or response["kind"]!="cooperative_approval_result" or response["nonce"]!=nonce:
                raise ValueError("cooperative approval response binding")
            fresh,fresh_pins=context.group_round(key,owner,remote,guard)
            if fresh!=rv or fresh_pins!=pins:
                raise ValueError("cooperative topology or trust changed")
            decision.read_approval(plan,remote,response["vote"],pins,time.time())
            return response["vote"]


def queue_cooperative_plan(context,key,plan,votes,guard):
    """Queue collected evidence for target-local frame commit, never a remote write."""
    from . import shared_group_decision as decision
    scopes=decision.validate_plan(plan);owner=wire.identity(keys.public_key(key))
    if plan["target"]["owner"]!=owner or not isinstance(votes,dict) or set(votes)!=set(scopes)-{owner}:
        raise ValueError("cooperative queue certificate incomplete")
    with control.transaction_admission(context.master,context.policy) as admitted:
        if not admitted or not guard(): return False
        for peer,proof in sorted(votes.items()):
            rv,pins=context.group_round(key,owner,peer,guard)
            if rv!=plan["round"] or pins is None or not set(scopes)<=set(pins): return False
            decision.read_approval(plan,peer,proof,pins,time.time())
        return frame.enqueue(context.runtime,{"kind":decision.COOPERATIVE_KIND,"plan":plan,"votes":votes})


def cooperative_action(context,key,owner,coordinator,offered,guard):
    """Return only a source action already committed to the local V2 journal.

    New action debits remain explicitly gated until the multi-share native
    execution and terminal settlement path is complete.
    """
    from . import shared_group_decision as decision
    rv,pins=context.group_round(key,owner,coordinator,guard)
    if pins is None: raise ValueError("cooperative action topology")
    b=contact.read_offer(offered,pins)
    plan=decision.verify_action_offer(b,pins)
    decision.verify_plan_event(b["certificate"],approved_pins=pins)
    if b["version"]!=7 or (b["source"],b["target"])!=(owner,coordinator):
        raise ValueError("cooperative action peer")
    store=WorldStore(context.root(key,coordinator,guard),readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,context.scope,key)
        if auth["scope"]!=b["sourceScope"]: raise ValueError("cooperative action source scope")
        old=contact.existing(store.db,"contact_attempt",b["id"])
        if old is not None:
            contact.verify(old,auth)
            if old["attempt"]["body"]["offer"]!=offered: raise ValueError("cooperative paid action conflict")
            return old["attempt"]
    finally: store.close()
    if (os.environ.get("NEONOCEAN_SHARED_COOPERATIVE_ACTIONS")=="1" and rv==plan["round"]
            and time.time()<plan["expiresAt"]):
        context.queue(key,coordinator,{"kind":"contact_attempt","offer":offered},guard)
    return None


def request_cooperative_action(context,identity_root,trust,network,address,port,expected_peer,offered,guard):
    """Pull a committed action using the existing pinned cooperative TLS lane."""
    from .shared_peer import private_endpoint
    from . import shared_group_decision as decision
    if not guard() or type(port) is not int or not 1<=port<=65535:
        raise ValueError("cooperative action route")
    ctx,local=tls.context(identity_root,trust,False)
    key,owner,_=local
    rv,pins=context.group_round(key,owner,expected_peer,guard)
    if pins is None: raise ValueError("cooperative action topology")
    b=contact.read_offer(offered,pins)
    plan=decision.verify_action_offer(b,pins)
    decision.verify_plan_event(b["certificate"],approved_pins=pins)
    if (b["target"],b["source"])!=(owner,expected_peer) or rv!=plan["round"]:
        raise ValueError("cooperative action coordinator")
    ctx.set_alpn_protocols([ALPN_COOPERATIVE])
    nonce=secrets.token_hex(32)
    with socket.create_connection((private_endpoint(address,network),port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            remote,pub=trust.identify(sock.getpeercert(binary_form=True))
            if remote!=expected_peer or pins.get(remote)!=pub or sock.selected_alpn_protocol()!=ALPN_COOPERATIVE:
                raise ValueError("cooperative action negotiation")
            context.root(key,remote,guard)
            tls.send(sock,{"kind":"cooperative_action","nonce":nonce,"offer":offered},LIMIT)
            response=tls.receive(sock,LIMIT)
            if set(response)!={"kind","nonce","attempt"} or response["kind"]!="cooperative_action_result" or response["nonce"]!=nonce:
                raise ValueError("cooperative action response")
            attempt=response["attempt"]
            if attempt is None: return None
            d,verified=contact.read_attempt(attempt,pins)
            if d["offer"]!=offered or verified!=b: raise ValueError("cooperative action offer conflict")
            fresh,fresh_pins=context.group_round(key,owner,remote,guard)
            if fresh!=rv or fresh_pins!=pins: raise ValueError("cooperative action topology changed")
            return attempt


def queue_cooperative_actions(context,key,certificate,actions,guard):
    """Aggregate only the full independently signed action set."""
    if os.environ.get("NEONOCEAN_SHARED_COOPERATIVE_ACTIONS")!="1":
        return False
    from . import shared_group_decision as decision
    owner=wire.identity(keys.public_key(key))
    plan=certificate["plan"]
    if plan["target"]["owner"]!=owner: raise ValueError("cooperative actions coordinator")
    with control.transaction_admission(context.master,context.policy) as admitted:
        if not admitted or not guard(): return False
        for peer in sorted(decision.validate_plan(plan)):
            if peer==owner: continue
            rv,pins=context.group_round(key,owner,peer,guard)
            if rv!=plan["round"] or pins is None: return False
            decision.action_bundle(certificate,actions,pins,now=time.time())
        return frame.enqueue(context.runtime,{"kind":decision.COOPERATIVE_ACTIONS_KIND,
            "certificate":certificate,"actions":actions})


def cooperative_enabled():
    return os.environ.get("NEONOCEAN_SHARED_COOPERATIVE_ACTIONS")=="1"


def remember_cooperative_proposal(context,key,owner,remote,request,guard,now):
    """Untrusted TLS observation only. A proposal never pays or authorizes."""
    if not cooperative_enabled(): return False
    purpose=request["purpose"];species=request.get("actorSpecies")
    if (purpose,species) not in (("capture","orca"),("guard","humpback_whale")):
        raise ValueError("cooperative proposal species")
    if not wire.hex64(request["sourceScope"]) or not contact.uid(request["actor"]):
        raise ValueError("cooperative proposal identity")
    p=contact.point(request["position"])
    if not contact.edge(p,contact.seam(remote,owner),True): return False
    rv,pins=context.group_round(key,owner,remote,guard)
    if rv is None or pins is None: return False
    value={"owner":remote,"scope":request["sourceScope"],"subject":request["actor"],"species":species,
           "purpose":purpose,"position":p,"round":rv,"at":now}
    with context.cooperative_lock:
        rows=context.cooperative_proposals
        for k,r in list(rows.items()):
            if now-r["at"]>30 or r["round"]!=rv: rows.pop(k)
        rows[(remote,request["actor"])]=value
        if len(rows)>64:
            rows.pop(min(rows,key=lambda k:(rows[k]["at"],k)))
    return True


def select_cooperative_plan(data,food,biome,auth,rv,proposals,now):
    """Reuse existing roster/roles and real facing-contact constraints."""
    from . import shared_group_decision as decision
    owner=auth["owner"];scope=auth["scope"];issued=int(now)
    if not contact.compatible(data,"capture"): return None
    local={r["uuid"] for r in data["world"]["creatures"]}
    options=[]
    for raw in sorted(data["world"]["creatures"],key=lambda r:r["uuid"]):
        species=raw["spec"]["id"]
        if species not in boundary.PURSUIT_PREY: continue
        try:
            target=contact.resident(data,raw["uuid"],species,capture_target=True)
            if not contact.capture.target_ready(data,target,"orca"): continue
            pos=boundary.point(target["pos"])
        except (ValueError,KeyError,TypeError): continue
        for side in ("left","right"):
            if not contact.edge(pos,side,False): continue
            candidates=[p for p in proposals if p["round"]==rv and 0<=now-p["at"]<=30
                and p["owner"] in rv["members"] and p["subject"] not in local and p["owner"]!=owner
                and contact.seam(p["owner"],owner)==side and contact.distance(p["position"],pos,side)<=contact.REACH
                and contact.catalog_pair(food,biome,p["purpose"],p["species"],species)]
            # One hunter per distinct remote owner; no simulated remote actor.
            hunters=[];seen=set();subjects=set()
            for p in sorted(candidates,key=lambda r:(contact.distance(r["position"],pos,side),r["owner"],r["subject"])):
                if p["purpose"]!="capture" or p["owner"] in seen or p["subject"] in subjects: continue
                hunters.append(p);seen.add(p["owner"]);subjects.add(p["subject"])
                if len(hunters)==4: break
            if not hunters: continue
            members=[{k:p[k] for k in ("owner","scope","subject","species")} for p in hunters]
            # A real local hunter may satisfy the second-owner requirement.
            if len(hunters)==1:
                for actor in sorted(data["world"]["creatures"],key=lambda r:r["uuid"]):
                    if actor["spec"]["id"]!="orca" or data["ecology"].get("hunt_targets",{}).get(actor["uuid"])!=target["uuid"]: continue
                    try:
                        row=contact.resident(data,actor["uuid"],"orca")
                        pp=boundary.point(row["pos"])
                        if not contact.actor_ready(data,row,"capture") or contact.math.hypot(pp[0]-pos[0],pp[1]-pos[1])>22+min(35,float(row["spec"]["scale"])*12): continue
                    except (ValueError,KeyError,TypeError): continue
                    members.append({"owner":owner,"scope":scope,"subject":row["uuid"],"species":"orca"});break
            if len({m["owner"] for m in members})<2: continue
            lead=members[0]["subject"]
            for m in members: m["role"]="lead" if m["subject"]==lead else "pursue"
            guards=[]
            for p in sorted(candidates,key=lambda r:(contact.distance(r["position"],pos,side),r["owner"],r["subject"])):
                if p["purpose"]!="guard" or p["subject"] in subjects or any(m["owner"]==p["owner"] and m["scope"]!=p["scope"] for m in members+guards): continue
                guards.append({**{k:p[k] for k in ("owner","scope","subject","species")},"role":"intercept" if not guards else "guard"})
                subjects.add(p["subject"])
                if len(guards)==3: break
            roster=lambda m:(m["owner"],m["scope"],m["subject"])
            plan={"version":2 if guards else 1,"kind":"hunt","round":rv,"request":secrets.token_hex(32),
                "issuedAt":issued,"expiresAt":issued+decision.COOPERATIVE_TTL,
                "target":{"owner":owner,"scope":scope,"subject":target["uuid"],"species":species},
                "members":sorted(members,key=roster)}
            if guards: plan["defense"]={"protected":target["uuid"],"threat":lead,"members":sorted(guards,key=roster)}
            try: decision.validate_plan(plan)
            except ValueError: continue
            selected=[*hunters,*guards]
            positions={}
            for member in selected:
                proposal=next(p for p in candidates if all(p[k]==member[k] for k in ("owner","scope","subject","species")))
                positions[member["subject"]]=proposal["position"]
            options.append(((-len(hunters),-len(guards),target["uuid"],side),plan,positions))
    if not options: return None
    _,plan,positions=min(options,key=lambda r:r[0])
    return plan,positions


def cooperative_tick(context,identity_root,trust,network,guard):
    """Bounded automatic coordinator driven by the existing contact worker.

    No new transport or persistent ledger. Only committed certificates
    authorize action requests. After process loss the abandoned plan expires;
    already-paid participants recover through the existing terminal lane.
    """
    if not cooperative_enabled() or not guard(): return False
    from . import shared_group_decision as decision,shared_v2_capsule as cap
    key,owner,_=keys.device(identity_root);now=time.time()
    active=context.cooperative_active
    if active is not None and now>=active["plan"]["expiresAt"]:
        context.cooperative_active=None;active=None
    if (context.runtime/"v2-frame-request.json").exists(): return False
    with context.cooperative_lock:
        routes={o:r for o,r in context.cooperative_routes.items() if now-r[2]<=60}
        proposals=[p for p in context.cooperative_proposals.values() if p["owner"] in routes and now-p["at"]<=30]
    if not routes: return False
    peer=next(iter(sorted(routes)))
    if active is not None:
        remote=sorted(set(decision.validate_plan(active["plan"]))-{owner})
        if not remote or any(o not in routes for o in remote): return False
        peer=remote[0]
    rv,pins=context.group_round(key,owner,peer,guard)
    if rv is None or pins is None: return False
    root=context.root(key,peer,guard)
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,context.scope,key);snapshot=store.load()
        if active is None:
            food=boundary.food_web(context.repo,snapshot["data"])
            _,desc=contact.runtime.project(snapshot,context.repo,now)
            selected=select_cooperative_plan(snapshot["data"],food,desc["biome"],auth,rv,proposals,now)
            if selected is None: return False
            plan,positions=selected
            # Do not replace a still-live retained plan after a restart.
            import json
            for payload, in store.db.execute("SELECT payload FROM "+v2.TABLE+" WHERE kind=?",(decision.COOPERATIVE_KIND,)):
                old=json.loads(payload)["plan"]
                if old["target"]["subject"]==plan["target"]["subject"] and old["expiresAt"]>now: return False
            vote=decision.approve_plan(store,key,pins,plan,rv,now)
            active={"plan":plan,"positions":positions,"vote":vote,"votes":{},"offers":{},"actions":{}}
            context.cooperative_active=active
        plan=active["plan"]
        if rv!=plan["round"]:
            context.cooperative_active=None;return False
        certificate_id=cap.hash_value({"domain":"cooperative-plan-journal-v1","request":plan["request"]})
        certificate=v2.existing(store.db,certificate_id,decision.COOPERATIVE_KIND)
        aggregate_id=cap.hash_value({"domain":"cooperative-actions-journal-v1","request":plan["request"]})
        if v2.existing(store.db,aggregate_id,decision.COOPERATIVE_ACTIONS_KIND) is not None:
            context.cooperative_active=None;return True
        if certificate is not None:
            decision.verify_plan_event(certificate,auth,pins)
            # Recheck local opening readiness before spending remote energy.
            decision._local_ready(plan,snapshot["data"],auth)
            if certificate["plan"]!=plan: raise ValueError("cooperative retained plan conflict")
            activation=v2.target_activation(context.master,context.scope)
            for member in decision.participants(plan):
                subject=member["subject"]
                if member["owner"]==owner or subject in active["offers"]: continue
                purpose="guard" if member in decision.defensive_members(plan) else "capture"
                offer=contact.make_offer(snapshot,context.repo,key,pins,auth,activation,member["owner"],member["scope"],
                    subject,purpose,active["positions"][subject],secrets.token_hex(32),now,
                    actor_species=member["species"],certificate=certificate)
                if offer is None: return False
                active["offers"][subject]=offer
    finally: store.close()
    remote=sorted(set(decision.validate_plan(plan))-{owner})
    if any(o not in routes for o in remote): return False
    # All network IO is outside the SQLite read transaction.
    if certificate is None:
        for o in remote:
            if o not in active["votes"]:
                if not guard() or time.time()>=plan["expiresAt"]: return False
                address,port,_=routes[o]
                active["votes"][o]=request_cooperative_approval(context,identity_root,trust,network,address,port,o,
                    plan,active["vote"],guard)
        return queue_cooperative_plan(context,key,plan,active["votes"],guard)
    for member in decision.participants(plan):
        subject=member["subject"];o=member["owner"]
        if o==owner or subject in active["actions"]: continue
        if not guard() or time.time()>=plan["expiresAt"]: return False
        address,port,_=routes[o]
        attempt=request_cooperative_action(context,identity_root,trust,network,address,port,o,active["offers"][subject],guard)
        if attempt is not None: active["actions"][subject]=attempt
    expected={m["subject"] for m in decision.participants(plan) if m["owner"]!=owner}
    if set(active["actions"])!=expected: return False
    return queue_cooperative_actions(context,key,certificate,active["actions"],guard)


def reply(context,sock,local,remote,pins,guard):
    key,owner,pub=local
    request=tls.receive(sock,LIMIT)
    if not isinstance(request,dict) or not wire.hex64(request.get("nonce")):
        raise ValueError("contact request nonce")
    nonce=request["nonce"];kind=request.get("kind")
    root=context.root(key,remote,guard)
    if kind=="cooperative_counter_result":
        if sock.selected_alpn_protocol() not in (ALPN_COOPERATIVE,ALPN_GROUP_DECISION) or set(request)!={"kind","nonce","attempt"}:
            raise ValueError("counter recovery request")
        attempt=request["attempt"];_,b=contact.read_attempt(attempt,pins)
        if b["version"]!=7 or (b["source"],b["target"])!=(owner,remote):
            raise ValueError("counter recovery peer")
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.owner_scope(store,context.scope,key)
            ack=contact.existing(store.db,"contact_ack",b["id"])
            if ack is not None:
                contact.verify(ack,auth)
                if ack["attempt"]!=attempt: raise ValueError("counter recovery exact attempt")
                if "counterReceipt" not in ack:
                    from .shared_capture_receipt import recover_counter_ack
                    ack=recover_counter_ack(ack,key,auth)
        finally: store.close()
        context.root(key,remote,guard)
        tls.send(sock,{"kind":"cooperative_counter_result_reply","nonce":nonce,"ack":ack},LIMIT)
        return
    if kind=="cooperative_terminal":
        if sock.selected_alpn_protocol() not in (ALPN_COOPERATIVE,ALPN_GROUP_DECISION) or set(request)!={"kind","nonce","attempt"}:
            raise ValueError("cooperative terminal request")
        attempt=request["attempt"];_,b=contact.read_attempt(attempt,pins)
        if b["version"]!=7 or (b["source"],b["target"])!=(remote,owner):
            raise ValueError("cooperative terminal peer")
        from . import shared_capture_receipt as execution
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.owner_scope(store,context.scope,key)
            if auth["scope"]!=b["targetScope"]: raise ValueError("cooperative terminal scope")
            proof=execution.issue_cooperative_terminal(store,key,attempt,pins,time.time())
        finally: store.close()
        context.root(key,remote,guard)
        tls.send(sock,{"kind":"cooperative_terminal_result","nonce":nonce,"receipt":proof},LIMIT)
        return
    if sock.selected_alpn_protocol()==ALPN_COOPERATIVE:
        if kind=="cooperative_action":
            if set(request)!={"kind","nonce","offer"}: raise ValueError("cooperative action request")
            attempt=cooperative_action(context,key,owner,remote,request["offer"],guard)
            context.root(key,remote,guard)
            tls.send(sock,{"kind":"cooperative_action_result","nonce":nonce,"attempt":attempt},LIMIT)
            return
        if kind!="cooperative_approval" or set(request)!={"kind","nonce","plan","coordinatorVote"}:
            raise ValueError("cooperative approval request")
        proof=cooperative_approval(context,key,owner,remote,request["plan"],request["coordinatorVote"],guard)
        context.root(key,remote,guard)
        tls.send(sock,{"kind":"cooperative_approval_result","nonce":nonce,"vote":proof},LIMIT)
        return
    if kind=="group_decision":
        if sock.selected_alpn_protocol()!=ALPN_GROUP_DECISION or set(request)!={"kind","nonce","view","vote"}:
            raise ValueError("shared group decision request")
        from . import shared_group_view as view, shared_group_decision as decision
        proof,rv,all_pins=context.group_observation(key,owner,remote,nonce,guard)
        endorsement=None
        if proof is not None:
            stamp=time.time()
            local_body=view.read(proof,owner,remote,nonce,all_pins,rv,stamp)
            remote_body=view.read(request["view"],remote,owner,nonce,all_pins,rv,stamp)
            context.group_views.retain(rv,local_body,remote_body)
            context.group_views.retain_vote(request["vote"],remote,all_pins,rv,stamp)
            endorsement=decision.issue(key,all_pins,context.group_views.current_candidate(rv,stamp),stamp)
            context.group_views.retain_vote(endorsement,owner,all_pins,rv,stamp)
        context.root(key,remote,guard)
        tls.send(sock,{"kind":"group_decision_result","nonce":nonce,"view":proof,"vote":endorsement},LIMIT)
        return
    if kind=="group_view":
        if sock.selected_alpn_protocol()!=ALPN_GROUP_VIEW or set(request)!={"kind","nonce"}:
            raise ValueError("shared group view request")
        proof,_,_=context.group_observation(key,owner,remote,nonce,guard)
        context.root(key,remote,guard)
        tls.send(sock,{"kind":"group_view_result","nonce":nonce,"view":proof},LIMIT)
        return
    if kind=="contact_offer":
        extended=sock.selected_alpn_protocol() in (ALPN_V2,ALPN_V3,ALPN_V4,ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION)
        if request.get("purpose")=="group" and sock.selected_alpn_protocol() not in (ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION): raise ValueError("shared group negotiation")
        if request.get("purpose")=="capture" and sock.selected_alpn_protocol() not in (ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION): raise ValueError("native capture negotiation")
        if request.get("purpose")=="territory" and sock.selected_alpn_protocol() not in (ALPN_V4,ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION): raise ValueError("contact territory negotiation")
        if request.get("purpose")=="school" and sock.selected_alpn_protocol() not in (ALPN_V3,ALPN_V4,ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION): raise ValueError("contact school negotiation")
        expected={"kind","nonce","sourceScope","actor","purpose","position"}
        if extended: expected.add("actorSpecies")
        if set(request)!=expected or extended and not isinstance(request["actorSpecies"],str):
            raise ValueError("contact offer request")
        if request["purpose"]=="guard" and (not cooperative_enabled() or sock.selected_alpn_protocol()!=ALPN_GROUP_DECISION):
            raise ValueError("cooperative guard negotiation")
        if cooperative_enabled() and sock.selected_alpn_protocol()==ALPN_GROUP_DECISION and request["purpose"] in ("capture","guard"):
            remember_cooperative_proposal(context,key,owner,remote,request,guard,time.time())
            context.root(key,remote,guard)
            # A proposal is not a bilateral capture offer. The existing
            # coordinator will authorize and issue V7 offers independently.
            tls.send(sock,{"kind":"contact_offer_result","nonce":nonce,"offer":None},LIMIT)
            return
        offered=None
        if context.authority(key,owner,remote,guard):
            store=WorldStore(root,readonly=True)
            try:
                store.db.execute("BEGIN")
                auth=v2.owner_scope(store,context.scope,key);current=store.load()
                contact.capacity(store.db,"contact_result")
                offered=contact.make_offer(current,context.repo,key,pins,auth,v2.target_activation(context.master,context.scope),
                    remote,request["sourceScope"],request["actor"],request["purpose"],request["position"],nonce,time.time(),actor_species=request.get("actorSpecies"))
            finally: store.close()
        context.root(key,remote,guard)
        tls.send(sock,{"kind":"contact_offer_result","nonce":nonce,"offer":offered},LIMIT)
        return
    if kind=="native_capture_execution":
        if sock.selected_alpn_protocol() not in (ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION) or set(request)!={"kind","nonce","attempt","admission"}:
            raise ValueError("native execution request")
        attempt=request["attempt"];admission=request["admission"];_,b=contact.read_attempt(attempt,pins)
        if (b["source"],b["target"])!=(remote,owner): raise ValueError("native execution peer")
        from . import shared_capture_receipt as execution
        store=WorldStore(root,readonly=True)
        try:
            store.db.execute("BEGIN")
            auth=v2.owner_scope(store,context.scope,key)
            if auth["scope"]!=b["targetScope"]: raise ValueError("native execution scope")
            proof=execution.issue(store,key,attempt,admission,pins)
        finally: store.close()
        context.root(key,remote,guard)
        tls.send(sock,{"kind":"native_capture_execution_result","nonce":nonce,"receipt":proof},LIMIT)
        return
    if kind not in ("contact_deliver","contact_receipt") or set(request)!={"kind","nonce","attempt"}:
        raise ValueError("contact delivery request")
    attempt=request["attempt"];d,b=contact.read_attempt(attempt,pins)
    if b["version"]==7: raise ValueError("cooperative action requires dedicated lane")
    if b["version"]==6 and sock.selected_alpn_protocol() not in (ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION) or b["version"]==5 and sock.selected_alpn_protocol() not in (ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION) or b["version"]==4 and sock.selected_alpn_protocol() not in (ALPN_V4,ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION) or b["version"]==3 and sock.selected_alpn_protocol() not in (ALPN_V3,ALPN_V4,ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION) or b["version"]==2 and sock.selected_alpn_protocol()==ALPN: raise ValueError("contact version negotiation")
    if (b["source"],b["target"])!=(remote,owner): raise ValueError("contact delivery peer")
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,context.scope,key)
        if auth["scope"]!=b["targetScope"]: raise ValueError("contact delivery scope")
        prior=contact.existing(store.db,"contact_result",b["id"])
        if prior is not None:
            contact.verify(prior,auth)
            if prior["attempt"]!=attempt: raise ValueError("contact delivery conflict")
            result=prior["result"]
        else: result=None
    finally: store.close()
    if result is None and kind=="contact_deliver":
        now=time.time()
        # A late attempt may be resolved as a miss without a new topology
        # grant; a live hit always needs a fresh retained term at frame commit.
        if now>=d["at"] and (now>=min(b["expiresAt"],d["at"]+contact.CONTACT_TTL) or context.authority(key,owner,remote,guard)):
            context.queue(key,remote,{"kind":"contact_result","attempt":attempt},guard)
    context.root(key,remote,guard)
    tls.send(sock,{"kind":"contact_delivery_result","nonce":nonce,"result":result},LIMIT)

def exchange(context,identity_root,trust,network,address,port,guard):
    from .shared_peer import private_endpoint
    if not guard() or type(port) is not int or not 1<=port<=65535: return False
    ctx,local=tls.context(identity_root,trust,False)
    key,owner,pub=local;ctx.set_alpn_protocols(list(PROTOCOLS))
    with socket.create_connection((private_endpoint(address,network),port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            remote,remote_pub=trust.identify(sock.getpeercert(binary_form=True))
            if remote==owner or sock.selected_alpn_protocol() not in PROTOCOLS or not guard(): return False
            extended=sock.selected_alpn_protocol() in (ALPN_V2,ALPN_V3,ALPN_V4,ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION)
            school=sock.selected_alpn_protocol() in (ALPN_V3,ALPN_V4,ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION)
            territorial=sock.selected_alpn_protocol() in (ALPN_V4,ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION)
            native_capture=sock.selected_alpn_protocol() in (ALPN_CAPTURE,ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION)
            persistent_group=sock.selected_alpn_protocol() in (ALPN_GROUP,ALPN_GROUP_VIEW,ALPN_GROUP_DECISION)
            pins={owner:pub,remote:remote_pub}
            root=context.root(key,remote,guard)
            # Reuse the existing bounded worker, without interrupting a
            # live contact delivery or adding a separate network thread.
            decision_supported=sock.selected_alpn_protocol()==ALPN_GROUP_DECISION
            if decision_supported and cooperative_enabled():
                with context.cooperative_lock:
                    context.cooperative_routes[remote]=(address,port,time.time())
            # Terminal recovery does not require the old term, nor enable
            # fresh actions. Scan retained attempts fairly after reconnect.
            context.counter_turns[remote]=(context.counter_turns.get(remote,0)+1)%4
            if decision_supported and context.counter_turns[remote]==2:
                from . import shared_capture_receipt as execution
                probe=WorldStore(root,readonly=True)
                try:
                    probe.db.execute("BEGIN")
                    auth=v2.owner_scope(probe,context.scope,key)
                    attempt,cursor=execution.pending_counter_confirmation(probe,remote,context.counter_cursors.get(remote,""))
                    context.counter_cursors[remote]=cursor
                finally: probe.close()
                if attempt is not None:
                    nonce=secrets.token_hex(32)
                    tls.send(sock,{"kind":"cooperative_counter_result","nonce":nonce,"attempt":attempt},LIMIT)
                    response=tls.receive(sock,LIMIT)
                    if set(response)!={"kind","nonce","ack"} or response["kind"]!="cooperative_counter_result_reply" or response["nonce"]!=nonce:
                        raise ValueError("counter recovery response")
                    ack=response["ack"]
                    if ack is None: return False
                    if ack["attempt"]!=attempt: raise ValueError("counter recovery exact request")
                    event=execution.counter_confirmation_event(ack)
                    probe=WorldStore(root,readonly=True)
                    try:
                        probe.db.execute("BEGIN")
                        auth=v2.owner_scope(probe,context.scope,key)
                        execution.verify_counter_confirmation(probe.db,event,auth,pins)
                    finally: probe.close()
                    return context.queue(key,remote,{"kind":execution.COUNTER_CONFIRMATION_KIND,"ack":ack},guard)
            context.cooperative_turns[remote]=(context.cooperative_turns.get(remote,0)+1)%4
            if decision_supported and context.cooperative_turns[remote]==0:
                from . import shared_capture_receipt as execution
                probe=WorldStore(root,readonly=True)
                try:
                    probe.db.execute("BEGIN")
                    v2.owner_scope(probe,context.scope,key)
                    pending,cursor=execution.cooperative_pending_page(probe,remote,pins,context.cooperative_cursors.get(remote,""))
                    context.cooperative_cursors[remote]=cursor
                finally: probe.close()
                if pending is not None:
                    nonce=secrets.token_hex(32);attempt=pending["attempt"]
                    tls.send(sock,{"kind":"cooperative_terminal","nonce":nonce,"attempt":attempt},LIMIT)
                    response=tls.receive(sock,LIMIT)
                    if set(response)!={"kind","nonce","receipt"} or response["kind"]!="cooperative_terminal_result" or response["nonce"]!=nonce:
                        raise ValueError("cooperative terminal response")
                    proof=response["receipt"]
                    if proof is None: return False
                    execution.verify_cooperative_terminal(proof,attempt,pins)
                    return context.queue(key,remote,{"kind":"contact_ack","attempt":attempt,"result":proof},guard)
            context.group_turns[remote]=(context.group_turns.get(remote,0)+1)%(2 if decision_supported else 3)
            if sock.selected_alpn_protocol() in (ALPN_GROUP_VIEW,ALPN_GROUP_DECISION) and context.group_turns[remote]==0:
                probe=WorldStore(root,readonly=True)
                try:
                    probe.db.execute("BEGIN")
                    pending=next(contact.unresolved(probe.db,remote,cooperative=False),None)
                finally: probe.close()
                if pending is None:
                    from . import shared_group_view as view
                    nonce=secrets.token_hex(32)
                    proof,rv,all_pins=context.group_observation(key,owner,remote,nonce,guard)
                    if proof is not None:
                        if decision_supported:
                            from . import shared_group_decision as decision
                            stamp=time.time()
                            local_body=view.read(proof,owner,remote,nonce,all_pins,rv,stamp)
                            context.group_views.retain(rv,local_body)
                            endorsement=decision.issue(key,all_pins,context.group_views.current_candidate(rv,stamp),stamp)
                            context.group_views.retain_vote(endorsement,owner,all_pins,rv,stamp)
                            tls.send(sock,{"kind":"group_decision","nonce":nonce,"view":proof,"vote":endorsement},LIMIT)
                        else:
                            tls.send(sock,{"kind":"group_view","nonce":nonce},LIMIT)
                        response=tls.receive(sock,LIMIT)
                        expected={"kind","nonce","view","vote"} if decision_supported else {"kind","nonce","view"}
                        if set(response)!=expected or response["kind"]!=("group_decision_result" if decision_supported else "group_view_result") or response["nonce"]!=nonce:
                            raise ValueError("shared group view response")
                        if response["view"] is None: return False
                        fresh,_=context.group_round(key,owner,remote,guard)
                        if fresh!=rv: return False
                        stamp=time.time()
                        local_body=view.read(proof,owner,remote,nonce,all_pins,rv,stamp)
                        remote_body=view.read(response["view"],remote,owner,nonce,all_pins,rv,stamp)
                        context.group_views.retain(rv,local_body,remote_body)
                        if decision_supported:
                            context.group_views.retain_vote(response["vote"],remote,all_pins,rv,stamp)
                            endorsement=decision.issue(key,all_pins,context.group_views.current_candidate(rv,stamp),stamp)
                            context.group_views.retain_vote(endorsement,owner,all_pins,rv,stamp)
                        return True
            store=WorldStore(root,readonly=True)
            try:
                store.db.execute("BEGIN")
                auth=v2.owner_scope(store,context.scope,key)
                prior=next(contact.unresolved(store.db,remote,cooperative=False),None)
                current=store.load()
                receipt_only=False
                execution_request=None
                context.execution_turns[remote]=(context.execution_turns.get(remote,0)+1)%4
                if native_capture and prior is None and context.execution_turns[remote]==0:
                    from . import shared_capture_receipt as execution
                    execution_request,cursor=execution.pending_page(store,remote,pins,context.execution_cursors.get(remote,""))
                    context.execution_cursors[remote]=cursor
                if execution_request is not None:
                    # Read-only socket request while this read transaction
                    # exists; release it before writing observational files.
                    pass
                # Alternate cold receipt-only recovery with normal contact.
                # Never redeliver a retired attempt as a new strike.
                context.recovery_turns[remote]=1-context.recovery_turns.get(remote,0)
                if execution_request is None and prior is None and context.recovery_turns[remote]==0:
                    prior,cursor=contact.cold_page(store.db,remote,context.cold_cursors.get(remote,""),cooperative=False)
                    context.cold_cursors[remote]=cursor
                    receipt_only=prior is not None
                if execution_request is not None:
                    attempt=None
                elif prior is not None:
                    d,b,_,_=contact.verify(prior,auth)
                    if b["version"]==6 and not persistent_group or b["version"]==5 and not native_capture or b["version"]==4 and not territorial or b["version"]==3 and not school or b["version"]==2 and not extended: return False
                    if not receipt_only and time.time()<min(b["expiresAt"],d["at"]+contact.CONTACT_TTL):
                        # Do not deliver a live hit after the source has moved
                        # away or lost its resident. After expiry only miss.
                        try:
                            row=contact.resident(current["data"],b["actor"],contact.offer_pair(b)[0])
                            p=boundary.point(row["pos"])
                            if not contact.edge(p,contact.seam(owner,remote),True) or contact.distance(p,b["targetPosition"],contact.seam(owner,remote))>contact.REACH:
                                receipt_only=True
                        except (ValueError,KeyError,TypeError): receipt_only=True
                    attempt=prior["attempt"]
                else:
                    attempt=None
                    if (context.runtime/"v2-frame-request.json").exists() or not contact.compatible(current["data"],"school" if school else "pursuit"): return False
                    contact.capacity(store.db,"contact_attempt")
                    side=contact.seam(owner,remote);options=[]
                    for row in current["data"]["world"]["creatures"]:
                        species=row["spec"]["id"]
                        purpose={"orca":"pursuit","humpback_whale":"defense"}.get(species)
                        if extended and species in contact.SHARKS: purpose="pursuit"
                        if native_capture and species=="orca" and contact.capture.enabled(current["data"]): purpose="capture"
                        if decision_supported and cooperative_enabled() and species=="humpback_whale" and contact.capture.enabled(current["data"]): purpose="guard"
                        if school and species in contact.SCHOOL_SPECIES: purpose="group" if persistent_group else "school"
                        if purpose=="group":
                            # A local active pair can only renew with the same owner.
                            if not contact.group.compatible_actor(row,remote,None,time.time()): continue
                        if territorial and species in contact.territory.SPECIES: purpose="territory"
                        if purpose is None or not contact.compatible(current["data"],purpose): continue
                        try:
                            row=contact.resident(current["data"],row["uuid"],row["spec"]["id"])
                            p=boundary.point(row["pos"])
                            if contact.edge(p,side,True) and contact.actor_ready(current["data"],row,purpose):
                                options.append((1280-p[0] if side=="left" else p[0],row["uuid"],purpose,p,species))
                        except (ValueError,KeyError,TypeError): continue
                    if not options: return False
                    # Rotate eligible actors across polls instead of repeatedly
                    # selecting the nearest animal with no compatible target.
                    options.sort()
                    _,actor,purpose,position,species=options[int(time.monotonic()//5)%len(options)]
            finally: store.close()
            nonce=secrets.token_hex(32)
            if execution_request is not None:
                from . import shared_capture_receipt as execution
                tls.send(sock,{"kind":"native_capture_execution","nonce":nonce,"attempt":execution_request["attempt"],"admission":execution_request["result"]},LIMIT)
                response=tls.receive(sock,LIMIT)
                if set(response)!={"kind","nonce","receipt"} or response["kind"]!="native_capture_execution_result" or response["nonce"]!=nonce:
                    raise ValueError("native execution response")
                proof=response["receipt"]
                if proof is None: return False
                context.root(key,remote,guard)
                execution.retain(root,execution_request,proof,pins)
                return True
            if attempt is not None:
                # Read-only receipt retrieval may finish a previously committed
                # hit even after the actor moved; it cannot enqueue damage.
                # Older peers reject this optional query; expiry restores the
                # original delivery path and its durable hit/miss replay.
                tls.send(sock,{"kind":"contact_receipt" if receipt_only else "contact_deliver","nonce":nonce,"attempt":attempt},LIMIT)
                response=tls.receive(sock,LIMIT)
                if set(response)!={"kind","nonce","result"} or response["kind"]!="contact_delivery_result" or response["nonce"]!=nonce:
                    raise ValueError("contact delivery response")
                result=response["result"]
                if result is None: return False
                contact.read_result(result,attempt,pins)
                request={"kind":"contact_ack","attempt":attempt,"result":result}
            else:
                if not context.authority(key,owner,remote,guard): return False
                proposal={"kind":"contact_offer","nonce":nonce,"sourceScope":auth["scope"],"actor":actor,
                    "purpose":purpose,"position":position}
                if extended: proposal["actorSpecies"]=species
                tls.send(sock,proposal,LIMIT)
                response=tls.receive(sock,LIMIT)
                if set(response)!={"kind","nonce","offer"} or response["kind"]!="contact_offer_result" or response["nonce"]!=nonce:
                    raise ValueError("contact offer response")
                offered=response["offer"]
                if offered is None: return False
                b=contact.read_offer(offered,pins)
                if b["version"]!=(6 if purpose=="group" else 5 if purpose=="capture" else 4 if purpose=="territory" else 3 if purpose=="school" else 2 if extended else 1) or contact.offer_pair(b)[0]!=species:
                    raise ValueError("contact offer species/version binding")
                if (b["source"],b["target"],b["sourceScope"],b["actor"],b["purpose"],b["sourcePosition"],b["nonce"])!=(owner,remote,auth["scope"],actor,purpose,position,nonce):
                    raise ValueError("contact offer request binding")
                if not context.authority(key,owner,remote,guard): return False
                request={"kind":"contact_attempt","offer":offered}
    return context.queue(key,remote,request,guard)
