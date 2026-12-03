"""Durable disposable migration authority outside the world rollback domain.

One immutable claim per owner and subject; one irreversible local decision
per claim. A crash between witness publication and SQLite commit permits
only the same decision to be retried. This is NOT a hardware monotonic
counter: loss/rollback of this directory as well as the world is outside
the guarantee. Never authorizes engine restart or reuse of a subject.
"""
from pathlib import Path
from . import shared_identity as keys, shared_contract as wire, shared_transaction as tx
from . import shared_settlement as settlement


def root_for(master,key):
    return settlement.external_root(Path(key).parent/"shared-migration-authority-v1",master)


def _owner(value,key):
    value=tx.intent(value)
    owner=wire.identity(keys.public_key(key))
    if owner not in (value["source"],value["target"]):
        raise ValueError("shared authority owner")
    return owner


def _name(value,kind):
    return kind+"-"+value["subject"]+".json"


def _signed(body,key):
    import hashlib
    msg=b"NeonOcean-SHARED-MIGRATION-AUTHORITY-V1\n"+hashlib.sha256(tx.canonical(body)).hexdigest().encode("ascii")
    return {"body":body,"proof":keys.sign(key,msg).hex()}


def _claim(master,value,key,prepare,pins,create):
    owner=_owner(value,key)
    tx.verify(value,"prepare",prepare,pins)
    root=root_for(master,key)
    expected=_signed({"version":1,"kind":"claim","owner":owner,
                      "intent":value,"prepare":prepare},key)
    name=_name(value,"claim")
    if create:
        settlement.put_once(root,name,expected)
    if settlement.private_read(root/name)!=expected:
        raise ValueError("shared migration authority claim conflict")
    return root,owner


def claim(master,value,key,prepare,pins):
    root,_=_claim(master,value,key,prepare,pins,True)
    path=root/_name(value,"decision")
    if path.exists() or path.is_symlink():
        raise ValueError("shared migration authority already decided")


def decision(master,value,key,prepare,pins,phase,peer,*,create):
    from . import shared_offline_apply as offline
    root,owner=_claim(master,value,key,prepare,pins,False)
    role="source" if owner==value["source"] else "target"
    allowed={"source":{"exported":"prepared","aborted":None},
             "target":{"imported":"exported","abort_acknowledged":"aborted"}}[role]
    if phase not in allowed:
        raise ValueError("shared migration authority phase")
    if allowed[phase] is not None:
        offline.verify(value,allowed[phase],peer,pins)
    elif peer is not None:
        raise ValueError("shared migration authority peer proof")
    body={"version":1,"kind":"decision","owner":owner,"intent":value,
          "phase":phase,"peerProof":peer}
    expected=_signed(body,key)
    name=_name(value,"decision")
    if create:
        settlement.put_once(root,name,expected)
    if settlement.private_read(root/name)!=expected:
        raise ValueError("shared migration authority decision conflict")


def pending_evidence(master,value,key,prepare,pins):
    """Inspect the exact retained decision, including its verified peer proof."""
    root,owner=_claim(master,value,key,prepare,pins,False)
    path=root/_name(value,"decision")
    if not path.exists() and not path.is_symlink():
        return None
    envelope=settlement.private_read(path)
    body=envelope["body"]
    decision(master,value,key,prepare,pins,body["phase"],body["peerProof"],create=False)
    return body


def pending(master,value,key,prepare,pins):
    body=pending_evidence(master,value,key,prepare,pins)
    return None if body is None else body["phase"]


def hold(world,seal,key,*,create):
    """Path-derived independent startup barrier, never a resume permit."""
    from deployment.software_release import shared_external_fence
    path=shared_external_fence(world)
    expected=_signed({"version":1,"kind":"world_quarantine",
                      "worldPathDigest":path.parent.name.removeprefix(".neonocean-shared-quarantine-"),
                      "seal":seal},key)
    if create:
        from deployment.software_release import require_shared_external_clear
        require_shared_external_clear(world)
        root=keys.private_dir(path.parent)
        # Persist the directory entry itself before any world effect.
        settlement.sync_dir(root.parent)
        settlement.put_once(root,path.name,expected)
    if settlement.private_read(path)!=expected:
        raise ValueError("shared external quarantine evidence mismatch")


def deadline(master,value,key,prepare,pins,*,create=False,seconds=120):
    """Immutable local source deadline; target cannot infer abort from time.

    Wall clock is deliberately not a remote timestamp. Clock correction
    backward delays timeout; correction forward may cancel an undecided
    source, but cannot reverse an already retained export decision.
    """
    import time
    import math
    root,owner=_claim(master,value,key,prepare,pins,False)
    if owner!=value["source"]: raise ValueError("shared deadline source only")
    name=_name(value,"deadline")
    path=root/name
    if create and not path.exists() and not path.is_symlink():
        if type(seconds) is not int or not 10<=seconds<=600:
            raise ValueError("shared deadline bounds")
        stamp=time.time()
        settlement.put_once(root,name,_signed({"version":1,"kind":"source_deadline",
            "intent":value,"owner":owner,"started":stamp,"seconds":seconds},key))
    if not path.exists() and not path.is_symlink():
        return None # legacy staged test data has no automatic timeout
    envelope=settlement.private_read(path);body=envelope["body"]
    if (set(body)!={"version","kind","intent","owner","started","seconds"}
            or body["version"]!=1 or body["kind"]!="source_deadline"
            or body["intent"]!=value or body["owner"]!=owner
            or type(body["started"]) not in (int,float) or not math.isfinite(body["started"])
            or type(body["seconds"]) is not int or not 10<=body["seconds"]<=600
            or envelope!=_signed(body,key)):
        raise ValueError("shared deadline evidence invalid")
    if create and seconds!=body["seconds"]: raise ValueError("shared deadline replay conflict")
    return body["started"]+body["seconds"]
