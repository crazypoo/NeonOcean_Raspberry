"""Local durable component-round proposal/acknowledgement.

A retained record is evidence, never a lease. A fresh authenticated component
must converge before it may be used again. This is not a global election term,
a quorum log, or rollback protection against cloning the whole identity root.
"""
import fcntl
import os
import stat
from pathlib import Path

from . import shared_contract as wire, shared_identity as keys
from . import shared_settlement as settlement, shared_transaction as tx

NAME="topology-round-v2.json"
LIMIT=16384


def validate(record,owner):
    fields={"version","owner","serial","roster","mesh","generations","coordinator","digest"}
    if (not isinstance(record,dict) or set(record)!=fields
            or type(record["version"]) is not int or record["version"]!=1
            or not wire.hex64(owner) or record["owner"]!=owner
            or type(record["serial"]) is not int or not 1<=record["serial"]<2**53):
        raise ValueError("shared retained round record")
    agreed=wire.topology_round(record["roster"],record["mesh"],record["generations"])
    if owner not in record["generations"] or any(record[k]!=agreed[k] for k in agreed):
        raise ValueError("shared retained round binding")
    return record


def retain(root,owner,roster,mesh,generations):
    """Serialize local updates and sync only on a different round.

    The caller has already checked the direct authenticated coordinator
    proposal (or is the coordinator). A malformed retained record is never
    silently replaced. Serial is local diagnostic ordering, not a group term.
    """
    from .shared_independent_release import atomic_private
    root=keys.private_dir(root)
    agreed=wire.topology_round(roster,mesh,generations)
    body={"version":1,"owner":owner,"roster":roster,"mesh":mesh,
          "generations":generations,**agreed}
    lock=os.open(root/".topology-round-v2.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        st=os.fstat(lock)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError("shared round lock")
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        path=root/NAME
        try: old=validate(settlement.private_read(path,limit=LIMIT),owner)
        except FileNotFoundError: old=None
        if old is not None and {k:v for k,v in old.items() if k!="serial"}==body:
            return old
        if old is not None:
            # Never accept a lower revision within the same member incarnation.
            for member,value in generations.items():
                previous=old["generations"].get(member)
                if previous and previous["epoch"]==value["epoch"] and previous["revision"]>value["revision"]:
                    raise ValueError("shared retained round revision regressed")
        record=validate({**body,"serial":1 if old is None else old["serial"]+1},owner)
        raw=tx.canonical(record)
        if len(raw)>LIMIT: raise ValueError("shared retained round budget")
        atomic_private(path,raw)
        return record
    finally: os.close(lock)
