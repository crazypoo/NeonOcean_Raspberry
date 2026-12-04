"""Persistent one-vote-per-term records, scoped to an approved roster.

These votes are a term fence, not a time lease or a general consensus log.
A retained vote cannot authorize work without fresh matching majority-component
evidence. Never silently overwrite damaged records or roll a term backwards.
"""
import fcntl
import os
import stat
from contextlib import contextmanager

from . import shared_contract as wire, shared_identity as keys
from . import shared_settlement as settlement, shared_transaction as tx

LIMIT=16384


def location(root,approved):
    return keys.private_dir(root)/("topology-term-"+wire.roster_digest(approved)+".json")


def validate(record,owner,approved):
    approved=set(approved)
    fields={"version","owner","term","roster","mesh","generations","coordinator","digest"}
    if (not isinstance(record,dict) or set(record)!=fields
            or type(record["version"]) is not int or record["version"]!=1
            or owner not in approved or record["owner"]!=owner
            or record["roster"]!=wire.roster_digest(approved)
            or type(record["term"]) is not int or not 1<=record["term"]<2**53):
        raise ValueError("shared retained term")
    agreed=wire.topology_round(record["roster"],record["mesh"],record["generations"])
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


def vote(root,owner,approved,mesh,generations,term):
    from .shared_independent_release import atomic_private
    approved=set(approved);root=keys.private_dir(root)
    roster=wire.roster_digest(approved)
    agreed=wire.topology_round(roster,mesh,generations)
    candidate=validate({"version":1,"owner":owner,"term":term,"roster":roster,
                        "mesh":mesh,"generations":generations,**agreed},owner,approved)
    path=location(root,approved)
    with admission(root) as held:
        if not held: raise ValueError("shared term lock busy or invalid")
        old=read(root,owner,approved)
        if old is not None:
            if term<old["term"] or (term==old["term"] and candidate!=old):
                raise ValueError("shared term already voted or regressed")
            if candidate==old: return old
            for member,value in generations.items():
                previous=old["generations"].get(member)
                if previous and previous["epoch"]==value["epoch"] and previous["revision"]>value["revision"]:
                    raise ValueError("shared term member revision regressed")
        raw=tx.canonical(candidate)
        if len(raw)>LIMIT: raise ValueError("shared term record budget")
        atomic_private(path,raw)
        return candidate


def candidate_term(retained,reports,digest):
    """Leader selects a new term only when necessary; no steady-state churn."""
    highest=max([retained["term"] if retained else 0,*[r["term"] for r in reports]])
    if (retained is not None and retained["digest"]==digest and retained["term"]==highest
            and all(r["term"]!=highest or r["voteDigest"]==digest for r in reports)):
        return highest
    if highest>=2**53-1: raise ValueError("shared term exhausted")
    return highest+1
