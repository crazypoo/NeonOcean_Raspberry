"""Explicit owner-approved joint-majority roster transition.

The local state and transition promise share the term admission lock. A
certificate is portable signed evidence, not an enrollment or remote command.
No unsigned change can replace an established mesh roster. First-use
bootstrap still depends on owner-approved trust and cannot prove the absence
of an earlier history on a new/reimaged identity.
"""
import argparse
import hashlib
from pathlib import Path
from . import shared_contract as wire, shared_identity as keys
from . import shared_settlement as settlement, shared_transaction as tx

NAME="topology-membership-v1.json"
LIMIT=32768
HISTORY_NAME="membership-history-progress-v1.json"
HISTORY_LIMIT=262144


def roster(value):
    if not isinstance(value,list) or not all(wire.hex64(x) for x in value) or value!=sorted(set(value)):
        raise ValueError("shared membership roster")
    wire.roster_digest(value)
    return value


def genesis(members):
    return hashlib.sha256(b"NeonOcean-membership-genesis-v1\n"+wire.roster_digest(members).encode()).hexdigest()


def proposal(value):
    fields={"version","old","new","parent"}
    if (not isinstance(value,dict) or type(value.get("version")) is not int
            or value["version"] not in (1,2)
            or set(value)!=(fields if value["version"]==1 else fields|{"abandoned"})
            or not wire.hex64(value["parent"])):
        raise ValueError("shared membership proposal")
    roster(value["old"]);roster(value["new"])
    if value["version"]==1:
        if value["old"]==value["new"] or not set(value["old"])&set(value["new"]):
            raise ValueError("shared membership transition overlap")
    else:
        choices=value["abandoned"]
        if (value["old"]!=value["new"] or not isinstance(choices,dict)
                or set(choices)!=set(value["old"]) or any(c is not None and not wire.hex64(c) for c in choices.values())
                or not any(c is not None for c in choices.values())):
            raise ValueError("shared membership recovery choices")
        # Every old voter has permanently sealed its actual choice. No old
        # proposal can ever obtain an old majority, including delayed votes.
        if any(wire.has_quorum(value["old"],{p for p,c in choices.items() if c==choice})
               for choice in set(choices.values())-{None}):
            raise ValueError("shared membership recovery possible majority")
    return value


def digest(value):
    return hashlib.sha256(b"NeonOcean-membership-transition-v1\n"+tx.canonical(proposal(value))).hexdigest()


def transcript(value):
    return b"NeonOcean-membership-vote-v1\n"+digest(value).encode("ascii")


def verify_votes(value):
    if not isinstance(value,dict) or set(value)!={"proposal","votes"}:
        raise ValueError("shared membership certificate")
    body=proposal(value["proposal"]);votes=value["votes"]
    union=set(body["old"])|set(body["new"])
    if not isinstance(votes,dict) or not set(votes)<=union:
        raise ValueError("shared membership votes")
    for owner,row in votes.items():
        if (not isinstance(row,dict) or set(row)!={"public","signature"}
                or not wire.hex64(row["public"]) or not isinstance(row["signature"],str)
                or not tx.HEX128.fullmatch(row["signature"])):
            raise ValueError("shared membership signature shape")
        pub=bytes.fromhex(row["public"])
        signed=(transcript(body) if body["version"]==1 else
                seal_transcript(owner,body["parent"],body["old"],body["abandoned"][owner]))
        if wire.identity(pub)!=owner or not keys.verify(pub,signed,bytes.fromhex(row["signature"])):
            raise ValueError("shared membership signature")
    return body


def joint_majority(value):
    body=value["proposal"];signers=set(value["votes"])
    if body["version"]==2: return signers==set(body["old"])
    return (wire.has_quorum(body["old"],signers&set(body["old"]))
            and wire.has_quorum(body["new"],signers&set(body["new"])))


def verify_certificate(value):
    body=verify_votes(value)
    if not joint_majority(value): raise ValueError("shared membership joint majority required")
    return body


def read(root,owner):
    try: value=settlement.private_read(keys.private_dir(root)/NAME,limit=LIMIT)
    except FileNotFoundError: return None
    if (not isinstance(value,dict) or set(value)!={"version","owner","members","epoch","pending"}
            or type(value["version"]) is not int or value["version"]!=1
            or value["owner"]!=owner or not wire.hex64(value["epoch"])):
        raise ValueError("shared membership record")
    roster(value["members"])
    pending=value["pending"]
    if pending is not None:
        proposal(pending)
        if pending["version"]!=1: raise ValueError("shared membership pending version")
        if (pending["parent"]!=value["epoch"] or pending["old"]!=value["members"]
                or owner not in set(pending["old"])|set(pending["new"])):
            raise ValueError("shared membership pending binding")
    elif owner not in value["members"]:
        # Retired identities keep the completed new roster as a tombstone.
        if value["epoch"]==genesis(value["members"]):
            raise ValueError("shared membership retired genesis")
    return value


def store(root,value):
    from .shared_independent_release import atomic_private
    raw=tx.canonical(value)
    if len(raw)>LIMIT: raise ValueError("shared membership record budget")
    atomic_private(keys.private_dir(root)/NAME,raw)


def initial(root,owner,members):
    """Migration from pre-membership versions: never silently choose among
    multiple previously used roster histories."""
    from . import shared_term_journal as journal
    members=roster(sorted(members))
    if owner not in members: raise ValueError("shared membership owner")
    expected=journal.location(root,members)
    history=list(Path(root).glob("topology-term-*.json"))
    if any(path!=expected for path in history):
        raise ValueError("shared membership prior roster requires recovery")
    old=journal.read_hold(root,owner)
    if old is not None and old["roster"]!=wire.roster_digest(members):
        raise ValueError("shared membership prior hold roster")
    value={"version":1,"owner":owner,"members":members,"epoch":genesis(members),"pending":None}
    store(root,value)
    return value


def staged_history(root,state):
    """A verified successor chain staged under the identity lock fences its
    exact anchor. A stale stage after pointer publication is harmless.
    Malformed evidence fails closed; normal operation needs no signature
    verification here. Only the history receiver writes this private file."""
    try: value=settlement.private_read(Path(root)/HISTORY_NAME,limit=HISTORY_LIMIT)
    except FileNotFoundError: return False
    if (not isinstance(value,dict) or set(value)!={"anchor","head","certificates"}
            or not wire.hex64(value["head"]) or not isinstance(value["certificates"],list)
            or not 1<=len(value["certificates"])<=MAX_HISTORY):
        raise ValueError("shared membership staged history")
    return value["anchor"]==state


def seal_transcript(owner,parent,members,choice):
    return b"NeonOcean-membership-recovery-seal-v1\n"+tx.canonical(
        {"owner":owner,"parent":parent,"members":members,"choice":choice})


def pending_choice(state):
    return None if state["pending"] is None else digest(state["pending"])


def seal_path(root,parent):
    if not wire.hex64(parent): raise ValueError("shared membership seal parent")
    return keys.private_dir(keys.private_dir(root)/"membership-seals")/(parent+".json")


def read_seal(root,state):
    try: value=settlement.private_read(seal_path(root,state["epoch"]),limit=LIMIT)
    except FileNotFoundError: return None
    expected={"version":1,"owner":state["owner"],"parent":state["epoch"],
              "members":state["members"],"choice":pending_choice(state)}
    if value!=expected: raise ValueError("shared membership seal binding")
    return value


def seal(root,owner,approved,parent,choice):
    """Owner-requested, irrevocable freeze of the exact old-epoch choice.
    Persist before releasing the admission lock; even unvoted identities
    can never vote for a new proposal on this sealed parent.
    """
    from . import shared_term_journal as journal
    with journal.admission(root) as held:
        if not held: raise ValueError("shared membership seal busy")
        state=read(root,owner)
        if (state is None or owner not in state["members"] or state["members"]!=sorted(approved)
                or state["epoch"]!=parent or pending_choice(state)!=choice or staged_history(root,state)):
            raise ValueError("shared membership seal changed")
        value={"version":1,"owner":owner,"parent":parent,"members":state["members"],"choice":choice}
        if read_seal(root,state) is None:
            settlement.put_once(seal_path(root,parent).parent,parent+".json",value,limit=LIMIT)
        return state


def recovery_status(root,key,owner,pub):
    state=read(root,owner)
    if state is None: return None
    sealed=read_seal(root,state) is not None
    vote=None
    if sealed:
        try: drained(root,owner)
        except (OSError,ValueError): pass
        else:
            vote={"public":pub.hex(),"signature":keys.sign(key,seal_transcript(owner,state["epoch"],state["members"],pending_choice(state))).hex()}
    cert=None
    if state["epoch"]!=genesis(state["members"]):
        try:
            current=retained_certificate(root,state["epoch"])
            if current["proposal"]["version"]==2: cert=current
        except FileNotFoundError: pass
    return {"parent":state["epoch"],"members":state["members"],"choice":pending_choice(state),
            "sealed":sealed,"vote":vote,"certificate":cert}


def require(root,owner,members,*,initialize=False):
    """Caller holds identity admission lock when initializing or voting."""
    state=read(root,owner)
    if state is None and initialize:
        state=initial(root,owner,members)
    if (state is None or state["members"]!=sorted(members)
            or owner not in state["members"] or state["pending"] is not None
            or staged_history(root,state) or read_seal(root,state) is not None):
        raise ValueError("shared membership transition required")
    return state


def active_epoch(root,owner,members):
    """Initialize first use before exchanging epochs; never initialize over
    a pending or retired record. All mutations share the identity lock."""
    from . import shared_term_journal as journal
    with journal.admission(root) as held:
        if not held: raise ValueError("shared membership lock busy")
        return require(root,owner,members,initialize=True)["epoch"]


def certificate_path(root,epoch):
    if not wire.hex64(epoch): raise ValueError("shared membership certificate epoch")
    return keys.private_dir(keys.private_dir(root)/"membership-certificates")/(epoch+".json")


def retain_certificate(root,certificate,body):
    """Keep the certificate before publishing the active membership pointer.
    Interrupted activation can retry with the same signed proposal."""
    from .shared_independent_release import atomic_private
    path=certificate_path(root,digest(body))
    try: previous=settlement.private_read(path,limit=LIMIT)
    except FileNotFoundError: previous=None
    if previous is not None:
        if verify_certificate(previous)!=body: raise ValueError("shared membership retained certificate conflict")
        return
    raw=tx.canonical(certificate)
    if len(raw)>LIMIT: raise ValueError("shared membership certificate budget")
    atomic_private(path,raw)


def retained_certificate(root,epoch):
    value=settlement.private_read(certificate_path(root,epoch),limit=LIMIT)
    if digest(verify_certificate(value))!=epoch: raise ValueError("shared membership certificate binding")
    return value


MAX_HISTORY=64


def history_page(root,owner,after,*,limit=3):
    """Return only a forward page from the locally installed history.
    A missing anchor or incomplete retained chain never invents a transition."""
    if not wire.hex64(after) or type(limit) is not int or not 1<=limit<=3:
        raise ValueError("shared membership history query")
    state=read(root,owner)
    if state is None: return {"head":None,"certificates":[]}
    head=state["epoch"];cursor=head;back=[]
    for _ in range(MAX_HISTORY+1):
        if cursor==after:
            return {"head":head,"certificates":list(reversed(back))[:limit]}
        if len(back)>=MAX_HISTORY: break
        try: cert=retained_certificate(root,cursor)
        except FileNotFoundError: break
        back.append(cert);cursor=cert["proposal"]["parent"]
    return {"head":head,"certificates":[]}


def check_successor(anchor,certificate,body):
    """A full joint certificate can supersede a minority promise, not a
    conflicting signature by this identity or an unrelated parent.
    Assumes old-roster voters do not equivocate."""
    if body["parent"]!=anchor["epoch"] or body["old"]!=anchor["members"]:
        raise ValueError("shared membership successor parent")
    if body["version"]==2:
        if anchor["owner"] not in body["abandoned"]:
            return # an identity already retired from the old roster
        if body["abandoned"][anchor["owner"]]!=pending_choice(anchor):
            raise ValueError("shared membership recovery local choice")
        return
    pending=anchor["pending"]
    if pending is not None and pending!=body and anchor["owner"] in certificate["votes"]:
        raise ValueError("shared membership conflicting local signature")


def retain_displaced_promise(root,anchor,certificate):
    body=verify_certificate(certificate)
    check_successor(anchor,certificate,body)
    pending=anchor["pending"]
    if pending is None or pending==body: return
    # Preserve evidence before moving the active pointer. No second vote for
    # this parent is produced; retries publish the same immutable audit.
    directory=keys.private_dir(keys.private_dir(root)/"membership-displaced")
    settlement.put_once(directory,anchor["epoch"]+".json",
        {"version":1,"owner":anchor["owner"],"parent":anchor["epoch"],
         "promise":pending,"successor":digest(body)},limit=LIMIT)


def validate_history(anchor,certificates):
    if not isinstance(certificates,list) or not 1<=len(certificates)<=MAX_HISTORY:
        raise ValueError("shared membership history length")
    epoch=anchor["epoch"];members=anchor["members"];seen={epoch}
    for cert in certificates:
        body=verify_certificate(cert)
        if body["parent"]!=epoch or body["old"]!=members:
            raise ValueError("shared membership history discontinuity")
        # Absence is an authenticated retirement, not a new genesis.
        # A later inclusion must itself carry a joint-majority certificate.
        if epoch==anchor["epoch"]:
            check_successor(anchor,cert,body)
        epoch=digest(body);members=body["new"]
        if epoch in seen: raise ValueError("shared membership history cycle")
        seen.add(epoch)
    return epoch,members


def activate_history(root,owner,anchor,certificates,approved,head):
    """Verify every signed link, retain all certificates, then publish once.
    Intermediate rosters never become the active local authorization."""
    from . import shared_term_journal as journal
    epoch,members=validate_history(anchor,certificates)
    if (epoch!=head or owner!=anchor["owner"]
            or (owner in members and members!=sorted(approved))):
        raise ValueError("shared membership history final policy")
    # An authenticated removal may publish a tombstone even when the local
    # trust policy still includes the owner. No round can use that state.
    with journal.admission(root) as held:
        if not held: raise ValueError("shared membership lock busy")
        current=read(root,owner)
        if current!=anchor: raise ValueError("shared membership history anchor changed")
        drained(root,owner)
        for cert in certificates: retain_certificate(root,cert,cert["proposal"])
        retain_displaced_promise(root,anchor,certificates[0])
        state={"version":1,"owner":owner,"members":members,"epoch":epoch,"pending":None}
        store(root,state)
        return state


def drained(root,owner):
    from . import shared_term_journal as journal
    old=journal.read_hold(root,owner)
    if old is not None and journal.hold_remaining(old,journal.boot_id(),journal.time.monotonic_ns()):
        raise ValueError("shared membership authority draining")


def matching_policy(owner,body,approved):
    members=sorted(approved)
    if owner not in members or members not in (body["old"],body["new"]):
        raise ValueError("shared membership local policy mismatch")


def unused_join_genesis(root,owner,state,body,approved):
    """A fresh new-only identity may have initialized an observation epoch
    before receiving the predecessor proof. Never replace a voted genesis."""
    from . import shared_term_journal as journal
    return (state is not None and owner not in body["old"] and owner in body["new"]
            and sorted(approved)==body["new"] and state["members"]==body["new"]
            and state["epoch"]==genesis(body["new"]) and state["pending"] is None
            and read_seal(root,state) is None
            and not list(Path(root).glob("topology-term-*.json"))
            and journal.read_hold(root,owner) is None)


def promise(root,key,owner,pub,body,approved):
    """Persist irrevocable local transition intent before producing a signature.
    Old members may sign only their exact active parent. New-only members
    must have no prior mesh history and an explicitly approved new roster."""
    from . import shared_term_journal as journal
    body=proposal(body);matching_policy(owner,body,approved)
    if body["version"]!=1: raise ValueError("shared recovery requires sealed choices")
    if wire.identity(pub)!=owner or keys.public_key(key)!=pub: raise ValueError("shared membership identity")
    with journal.admission(root) as held:
        if not held: raise ValueError("shared membership lock busy")
        state=read(root,owner)
        if state is not None and staged_history(root,state):
            raise ValueError("shared membership staged successor")
        if state is None:
            if owner in body["old"]:
                if sorted(approved)!=body["old"]: raise ValueError("shared old roster required")
                state=initial(root,owner,body["old"])
            else:
                if owner not in body["new"] or sorted(approved)!=body["new"] or list(Path(root).glob("topology-term-*.json")) or journal.read_hold(root,owner) is not None:
                    raise ValueError("shared membership join history")
                state={"version":1,"owner":owner,"members":body["old"],"epoch":body["parent"],"pending":body}
        if unused_join_genesis(root,owner,state,body,approved):
            state={"version":1,"owner":owner,"members":body["old"],"epoch":body["parent"],"pending":body}
        if state["members"]!=body["old"] or state["epoch"]!=body["parent"] or state["pending"] not in (None,body):
            raise ValueError("shared membership conflicting transition")
        if read_seal(root,state) is not None and state["pending"]!=body:
            raise ValueError("shared membership parent sealed")
        drained(root,owner)
        store(root,{**state,"pending":body})
        return {"public":pub.hex(),"signature":keys.sign(key,transcript(body)).hex()}


def activate(root,owner,certificate,approved):
    """Apply signed joint-majority transition locally, including retirement.
    A pending vote has no unilateral cancellation path. A verified joint
    successor may displace a minority promise without casting another vote."""
    from . import shared_term_journal as journal
    body=verify_certificate(certificate)
    matching_policy(owner,body,approved)
    if owner not in set(body["old"])|set(body["new"]): raise ValueError("shared membership unrelated identity")
    with journal.admission(root) as held:
        if not held: raise ValueError("shared membership lock busy")
        state=read(root,owner);epoch=digest(body)
        if state is not None and staged_history(root,state):
            raise ValueError("shared membership staged successor")
        if state is not None and state["members"]==body["new"] and state["epoch"]==epoch and state["pending"] is None:
            retain_certificate(root,certificate,body)
            return state
        if state is None:
            if owner in body["old"] or sorted(approved)!=body["new"] or list(Path(root).glob("topology-term-*.json")) or journal.read_hold(root,owner) is not None:
                raise ValueError("shared membership join history")
        elif not unused_join_genesis(root,owner,state,body,approved):
            check_successor(state,certificate,body)
        drained(root,owner)
        retain_certificate(root,certificate,body)
        if state is not None and state["epoch"]==body["parent"] and state["members"]==body["old"]:
            retain_displaced_promise(root,state,certificate)
        state={"version":1,"owner":owner,"members":body["new"],"epoch":epoch,"pending":None}
        store(root,state)
        return state


def main():
    import json
    from . import shared_auto, shared_tls
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identity-root",type=Path,required=True)
    parser.add_argument("--policy",type=Path,required=True)
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("inspect")
    export=sub.add_parser("certificate");export.add_argument("--epoch",required=True)
    for name in ("promise","activate"):
        command=sub.add_parser(name);command.add_argument("--evidence",type=Path,required=True)
    args=parser.parse_args()
    key,owner,pub=keys.device(args.identity_root);root=key.parent
    policy,_,_=shared_auto.read_policy(args.policy)
    approved={owner,*(shared_tls.Trust(policy["certificates"]).pins if policy["certificates"] else {})}
    if args.action=="inspect": result=read(root,owner)
    elif args.action=="certificate": result=retained_certificate(root,args.epoch)
    else:
        with args.evidence.open("rb") as stream: raw=stream.read(LIMIT+1)
        if len(raw)>LIMIT: raise ValueError("shared membership evidence budget")
        value=json.loads(raw)
        result=promise(root,key,owner,pub,value,approved) if args.action=="promise" else activate(root,owner,value,approved)
    print(json.dumps(result,separators=(",",":")))


if __name__=="__main__": main()
