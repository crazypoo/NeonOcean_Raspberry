"""Persistent one-vote-per-term records, scoped to an approved roster.

These votes are a term fence, not a time lease or a general consensus log.
A retained vote cannot authorize work without fresh matching majority-component
evidence. Never silently overwrite damaged records or roll a term backwards.
"""
import fcntl
import os
import stat
import time
import uuid
from pathlib import Path
from contextlib import contextmanager

from . import shared_contract as wire, shared_identity as keys
from . import shared_settlement as settlement, shared_transaction as tx

LIMIT=16384
HOLD_NAME="topology-authority-hold-v1.json"
HOLD_SECONDS=24
MIN_GRANT_SECONDS=12


def location(root,approved):
    return keys.private_dir(root)/("topology-term-"+wire.roster_digest(approved)+".json")


def validate(record,owner,approved):
    approved=set(approved)
    fields={"version","owner","term","roster","mesh","generations","coordinator","digest"}
    if (not isinstance(record,dict) or set(record) not in (fields,fields|{"membershipEpoch"})
            or type(record["version"]) is not int or record["version"] not in (1,2)
            or owner not in approved or record["owner"]!=owner
            or record["roster"]!=wire.roster_digest(approved)
            or type(record["term"]) is not int or not 1<=record["term"]<2**53):
        raise ValueError("shared retained term")
    epoch=record.get("membershipEpoch")
    if (record["version"]==2 and not wire.hex64(epoch)) or (record["version"]==1 and "membershipEpoch" in record):
        raise ValueError("shared retained membership epoch")
    agreed=wire.topology_round(record["roster"],record["mesh"],record["generations"],membership_epoch=epoch)
    if (owner not in record["generations"] or not wire.has_quorum(approved,record["generations"])
            or any(record[k]!=agreed[k] for k in agreed)):
        raise ValueError("shared retained term binding")
    return record


def read(root,owner,approved):
    path=location(root,approved)
    try: return validate(settlement.private_read(path,limit=LIMIT),owner,approved)
    except FileNotFoundError: return None


@contextmanager
def admission(root):
    """Nonblocking identity-local mutual exclusion for votes and new debits."""
    fd=None;held=False
    try:
        root=keys.private_dir(root)
        fd=os.open(root/".topology-term.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError("shared term lock")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        held=True
    except (OSError,ValueError): pass
    try: yield held
    finally:
        if fd is not None: os.close(fd)


def boot_id():
    # Supported Pi runtime is Linux; absent boot identity fails closed.
    return str(uuid.UUID(Path("/proc/sys/kernel/random/boot_id").read_text().strip()))


def read_hold(root,owner):
    try: value=settlement.private_read(keys.private_dir(root)/HOLD_NAME,limit=LIMIT)
    except FileNotFoundError: return None
    if (not isinstance(value,dict) or set(value)!={"version","owner","roster","term","digest","boot","untilNs"}
            or type(value["version"]) is not int or value["version"]!=1 or value["owner"]!=owner
            or not wire.hex64(value["roster"]) or not wire.hex64(value["digest"])
            or type(value["term"]) is not int or not 1<=value["term"]<2**53
            or type(value["untilNs"]) is not int or not 0<value["untilNs"]<2**63
            or not isinstance(value["boot"],str) or str(uuid.UUID(value["boot"]))!=value["boot"]):
        raise ValueError("shared authority hold")
    return value


def hold_remaining(value,boot,now_ns):
    if value is None: return 0
    if value["boot"]!=boot:
        # A reboot destroys the prior monotonic origin. Conservatively
        # wait the full hold interval from this boot before switching.
        return max(0,HOLD_SECONDS*10**9-now_ns)
    return max(0,value["untilNs"]-now_ns)


def matches_hold(value,record):
    return value is not None and all(value[k]==record[k] for k in ("owner","roster","term","digest"))


def grant(root,owner,approved,record):
    """Retain a bounded local promise before echoing active term authority.
    Identical holds are renewed in batches rather than fsyncing each heartbeat.
    """
    from .shared_independent_release import atomic_private
    root=keys.private_dir(root)
    with admission(root) as held:
        if not held: raise ValueError("shared authority lock busy")
        from . import shared_membership
        membership=shared_membership.require(root,owner,approved)
        if record.get("membershipEpoch")!=membership["epoch"]: raise ValueError("shared authority membership epoch changed")
        current=read(root,owner,approved)
        if current is None or current!=record: raise ValueError("shared authority vote changed")
        boot=boot_id();now=time.monotonic_ns()
        old=read_hold(root,owner)
        remaining=hold_remaining(old,boot,now)
        if remaining and (old["boot"]!=boot or not matches_hold(old,record)):
            raise ValueError("shared prior authority draining")
        if matches_hold(old,record) and old["boot"]==boot and remaining>=MIN_GRANT_SECONDS*10**9:
            return old
        value={"version":1,"owner":owner,"roster":record["roster"],"term":record["term"],
               "digest":record["digest"],"boot":boot,"untilNs":now+HOLD_SECONDS*10**9}
        atomic_private(root/HOLD_NAME,tx.canonical(value))
        return value


def active_hold(root,owner,record):
    if record is None: return False
    value=read_hold(root,owner)
    boot=boot_id()
    return (matches_hold(value,record) and value["boot"]==boot
            and hold_remaining(value,boot,time.monotonic_ns())>0)


def vote(root,owner,approved,mesh,generations,term):
    from .shared_independent_release import atomic_private
    approved=set(approved);root=keys.private_dir(root)
    roster=wire.roster_digest(approved)
    path=location(root,approved)
    with admission(root) as held:
        if not held: raise ValueError("shared term lock busy or invalid")
        from . import shared_membership
        membership=shared_membership.require(root,owner,approved,initialize=True)
        epoch=membership["epoch"]
        agreed=wire.topology_round(roster,mesh,generations,membership_epoch=epoch)
        candidate=validate({"version":2,"owner":owner,"term":term,"roster":roster,
                            "mesh":mesh,"generations":generations,"membershipEpoch":epoch,**agreed},owner,approved)
        old=read(root,owner,approved)
        if old is not None:
            if term<old["term"] or (term==old["term"] and candidate!=old):
                raise ValueError("shared term already voted or regressed")
            if candidate==old: return old
            for member,value in generations.items():
                previous=old["generations"].get(member)
                if previous and previous["epoch"]==value["epoch"] and previous["revision"]>value["revision"]:
                    raise ValueError("shared term member revision regressed")
        hold=read_hold(root,owner)
        if hold is not None:
            boot=boot_id();remaining=hold_remaining(hold,boot,time.monotonic_ns())
            if remaining and (hold["boot"]!=boot or not matches_hold(hold,candidate)):
                raise ValueError("shared prior authority draining")
        raw=tx.canonical(candidate)
        if len(raw)>LIMIT: raise ValueError("shared term record budget")
        atomic_private(path,raw)
        return candidate


def activation_path(root,epoch):
    if not wire.hex64(epoch): raise ValueError("shared activation epoch")
    return keys.private_dir(root)/("topology-activation-"+epoch+".json")


def activated(root,owner,approved,epoch):
    """Historical full-cohort readiness, not a current lease.
    Live majority, membership, term and hold checks remain mandatory."""
    try: value=settlement.private_read(activation_path(root,epoch),limit=LIMIT)
    except FileNotFoundError: return False
    record=validate(value,owner,approved)
    if record.get("membershipEpoch")!=epoch or set(record["generations"])!=set(approved):
        raise ValueError("shared activation binding")
    return True


def activate_cohort(root,owner,approved,record,reports):
    """Record first readiness only after all approved peers echo the exact
    full-cohort term. Caller supplies fresh authenticated TLS reports;
    this function does not accept network packets or unsigned remote files."""
    from . import shared_membership
    from .shared_independent_release import atomic_private
    approved=set(approved)
    record=validate(record,owner,approved)
    epoch=record.get("membershipEpoch")
    if not wire.hex64(epoch) or set(record["generations"])!=approved or set(reports)!=approved-{owner}:
        raise ValueError("shared activation incomplete cohort")
    for peer,value in reports.items():
        report=wire.validate_term_report(value)
        if (report.get("membershipEpoch")!=epoch or report["term"]!=record["term"]
                or report["digest"]!=record["digest"]
                or any(report[k]!=v for k,v in record["generations"][peer].items())):
            raise ValueError("shared activation mismatched peer")
    with admission(root) as held:
        if not held: raise ValueError("shared activation lock busy")
        if (shared_membership.require(root,owner,approved)["epoch"]!=epoch
                or read(root,owner,approved)!=record or not active_hold(root,owner,record)):
            raise ValueError("shared activation authority changed")
        if not activated(root,owner,approved,epoch):
            raw=tx.canonical(record)
            if len(raw)>LIMIT: raise ValueError("shared activation budget")
            atomic_private(activation_path(root,epoch),raw)
        return True


def candidate_term(retained,reports,digest):
    """Leader selects a new term only when necessary; no steady-state churn."""
    highest=max([retained["term"] if retained else 0,*[r["term"] for r in reports]])
    if (retained is not None and retained["digest"]==digest and retained["term"]==highest
            and all(r["term"]!=highest or r["voteDigest"]==digest for r in reports)):
        return highest
    if highest>=2**53-1: raise ValueError("shared term exhausted")
    return highest+1
