"""Bounded LAN gossip for owner-approved membership transitions.

TLS pins authorize transport only; every relayed vote is Ed25519 verified.
Automatic proposals require the local approved new roster and an established
parent. No policy edits, implicit trust, remote world writes or forced aborts.
"""
import socket
from pathlib import Path
from . import shared_membership as membership, shared_term_journal as journal
from . import shared_contract as wire, shared_control as control, shared_tls as tls
from . import shared_settlement as settlement, shared_transaction as tx
from .shared_independent_release import atomic_private

ALPN="neonocean-membership-v1"
LIMIT=16384
NAME="membership-exchange-v1.json"


def load_progress(root):
    try: value=settlement.private_read(Path(root)/NAME,limit=LIMIT)
    except FileNotFoundError: return None
    membership.verify_votes(value)
    return value


def retain_progress(root,value):
    raw=tx.canonical(value)
    if len(raw)>LIMIT: raise ValueError("shared membership exchange budget")
    atomic_private(Path(root)/NAME,raw)


def local_candidate(state,approved,owner):
    if state is None: return None
    if state["pending"] is not None:
        body=state["pending"]
        return body if sorted(approved) in (body["old"],body["new"]) else None
    if owner not in state["members"] or state["members"]==sorted(approved): return None
    return membership.proposal({"version":1,"old":state["members"],
                                "new":sorted(approved),"parent":state["epoch"]})


def current_certificate(root,state,approved):
    if (state is None or state["pending"] is not None or state["members"]!=sorted(approved)
            or state["epoch"]==membership.genesis(state["members"])):
        return None
    try: return membership.retained_certificate(root,state["epoch"])
    except FileNotFoundError: return None # pre-upgrade CLI state can reinstall


def step(local,approved,incoming=None):
    """One local reconciliation step. Callers serialize via control/policy lock.
    Partial evidence survives process restart. Never sign on another peer's
    request alone: the exact new policy or an existing local promise is required.
    """
    key,owner,pub=local;root=Path(key).parent;approved=set(approved)
    state=membership.read(root,owner)
    candidate=local_candidate(state,approved,owner)
    remote_body=None if incoming is None else membership.verify_votes(incoming)
    # A current certificate can finish an older peer's pending transition.
    # Do not let stale incoming proposals override the established pointer.
    if candidate is None and remote_body is not None and owner in remote_body["new"] and sorted(approved)==remote_body["new"]:
        fresh=(state is None and owner not in remote_body["old"]
               and not list(root.glob("topology-term-*.json")) and journal.read_hold(root,owner) is None)
        unused=membership.unused_join_genesis(root,owner,state,remote_body,approved)
        # A new-only join needs predecessor evidence from an approved overlap
        # signer before it can be placed into a durable pending state.
        predecessor=set(incoming["votes"])&set(remote_body["old"])&approved
        if (fresh or unused) and predecessor: candidate=remote_body
        elif state is not None and state["members"]==remote_body["new"] and state["epoch"]==membership.digest(remote_body):
            if membership.joint_majority(incoming):
                membership.activate(root,owner,incoming,approved)
    if candidate is None: return current_certificate(root,state,approved)
    cached=load_progress(root)
    votes=dict(cached["votes"]) if cached is not None and cached["proposal"]==candidate else {}
    if incoming is not None and remote_body==candidate: votes.update(incoming["votes"])
    evidence={"proposal":candidate,"votes":votes}
    # Already sufficient evidence can finish an interrupted installation
    # without requiring the local device to sign a redundant vote.
    if membership.joint_majority(evidence):
        retain_progress(root,evidence)
        try: membership.activate(root,owner,evidence,approved)
        except (OSError,ValueError): return evidence
        return current_certificate(root,membership.read(root,owner),approved) or evidence
    # Save verified remote votes before attempting a local promise. The
    # prior hold may need to drain, so retry the same candidate on next scan.
    if cached!=evidence: retain_progress(root,evidence)
    if owner not in votes:
        try: votes[owner]=membership.promise(root,key,owner,pub,candidate,approved)
        except (OSError,ValueError): return evidence
        evidence={"proposal":candidate,"votes":votes}
        retain_progress(root,evidence)
    if membership.joint_majority(evidence):
        try: membership.activate(root,owner,evidence,approved)
        except (OSError,ValueError): pass
    return evidence


def reconcile(master,policy,local,approved,guard,incoming=None):
    with control.transaction_admission(master,policy) as admitted:
        if not admitted or not guard(): raise ValueError("shared membership local admission")
        return step(local,approved,incoming)


def reply(sock,master,policy,local,approved,guard):
    if not guard(): raise ValueError("shared membership policy")
    request=tls.receive(sock,LIMIT)
    if set(request)!={"kind","nonce","evidence"} or request["kind"]!="membership_exchange" or not wire.hex64(request["nonce"]):
        raise ValueError("shared membership exchange request")
    result=reconcile(master,policy,local,approved,guard,request["evidence"])
    if not guard(): raise ValueError("shared membership policy changed")
    tls.send(sock,{"kind":"membership_result","nonce":request["nonce"],"evidence":result},LIMIT)


def exchange(master,policy,identity_root,trust,network,address,port,guard):
    from .shared_peer import private_endpoint
    if not guard() or type(port) is not int or not 1<=port<=65535: return False
    ctx,local=tls.context(identity_root,trust,False)
    approved={local[1],*trust.pins}
    ctx.set_alpn_protocols([ALPN])
    with socket.create_connection((private_endpoint(address,network),port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            remote,_=trust.identify(sock.getpeercert(binary_form=True))
            if remote==local[1] or sock.selected_alpn_protocol()!=ALPN or not guard(): return False
            evidence=reconcile(master,policy,local,approved,guard)
            nonce=wire.challenge()
            tls.send(sock,{"kind":"membership_exchange","nonce":nonce,"evidence":evidence},LIMIT)
            response=tls.receive(sock,LIMIT)
    if set(response)!={"kind","nonce","evidence"} or response["kind"]!="membership_result" or response["nonce"]!=nonce:
        raise ValueError("shared membership exchange response")
    if not guard(): return False
    reconcile(master,policy,local,approved,guard,response["evidence"])
    return True
