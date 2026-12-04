"""Offline settlement evidence; never grants restart or removes quarantine.

A separate owner-selected root survives ordinary world-directory replacement
only if that root is retained. This is not a hardware monotonic counter.
"""
import fcntl
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path
from . import shared_identity as keys, shared_contract as wire, shared_transaction as tx
from .neonpack import sync_dir

MAX_RECORDS=4096
MAX_BYTES=8192

def private_read(path,*,limit=MAX_BYTES):
    if type(limit) is not int or not 1<=limit<=256*1024: raise ValueError("shared evidence limit")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>limit:
            raise ValueError("shared settlement evidence file")
        raw=f.read(limit+1)
    value=json.loads(raw)
    if len(raw)>limit or raw!=tx.canonical(value): raise ValueError("shared settlement canonical evidence")
    return value

def put_once(root,name,value,*,limit=MAX_BYTES):
    """Immutable publication: fsync before exclusive hard-link and directory sync."""
    root=Path(root)
    path=root/name
    raw=tx.canonical(value)
    if type(limit) is not int or not 1<=limit<=256*1024 or len(raw)>limit: raise ValueError("shared settlement evidence budget")
    fd,temp=tempfile.mkstemp(prefix=".pending-",dir=root)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(raw);f.flush();os.fsync(f.fileno())
        try: os.link(temp,path)
        except FileExistsError:
            if private_read(path,limit=limit)!=value: raise ValueError("shared settlement immutable conflict")
    finally:
        os.unlink(temp)
    sync_dir(root)
    return value

def statement(value,exported,imported):
    # Proofs are verified separately against pins at both endpoints.
    value=tx.intent(value)
    if not all(isinstance(v,str) and tx.HEX128.fullmatch(v) for v in (exported,imported)):
        raise ValueError("shared settlement proof shape")
    return {"version":1,"intent":value,"exported":exported,"imported":imported}

def transcript(body):
    return b"NeonOcean-SHARED-SETTLED-V1\n"+hashlib.sha256(tx.canonical(body)).hexdigest().encode("ascii")

def validate_evidence(body,proof,pins):
    from .shared_offline_apply import verify
    if not isinstance(body,dict) or set(body)!={"version","intent","exported","imported"} or type(body["version"]) is not int or body["version"]!=1:
        raise ValueError("shared settlement statement")
    value=tx.intent(body["intent"])
    verify(value,"exported",body["exported"],pins)
    verify(value,"imported",body["imported"],pins)
    pub=pins.get(value["source"])
    if not isinstance(pub,bytes) or wire.identity(pub)!=value["source"] or not isinstance(proof,str) or not tx.HEX128.fullmatch(proof) or not keys.verify(pub,transcript(body),bytes.fromhex(proof)):
        raise ValueError("shared settlement source acknowledgement")
    return value

def external_root(root,master):
    root=Path(root).resolve();master=Path(master).resolve()
    if root==master or master in root.parents or root in master.parents:
        raise ValueError("shared settlement root must be separate from world master")
    return keys.private_dir(root)

def local_transcript(row):
    return b"NeonOcean-SHARED-LOCAL-LEDGER-V1\n"+hashlib.sha256(tx.canonical(row)).hexdigest().encode("ascii")

def read_chain(root,owner,pins):
    owner_record=private_read(root/"owner.json")
    if owner_record!={"version":1,"owner":owner}: raise ValueError("shared settlement owner mismatch")
    pub=pins.get(owner)
    if not isinstance(pub,bytes) or wire.identity(pub)!=owner: raise ValueError("shared settlement local pin")
    files=sorted(root.glob("record-*.json"))
    if len(files)>MAX_RECORDS: raise ValueError("shared settlement ledger capacity")
    previous="0"*64;rows=[];ids=set();subjects=set()
    for index,path in enumerate(files,1):
        if path.name!=f"record-{index:08d}.json": raise ValueError("shared settlement sequence gap")
        envelope=private_read(path)
        if not isinstance(envelope,dict) or set(envelope)!={"record","localProof"}: raise ValueError("shared settlement record envelope")
        row=envelope["record"];local_proof=envelope["localProof"]
        if not isinstance(row,dict) or set(row)!={"version","sequence","previous","owner","head","headDigest","body","proof"} or type(row["version"]) is not int or row["version"]!=1 or type(row["sequence"]) is not int or row["sequence"]!=index or row["previous"]!=previous or row["owner"]!=owner or type(row["head"]) is not int or row["head"]<=0 or not wire.hex64(row["headDigest"]):
            raise ValueError("shared settlement chain mismatch")
        if not isinstance(local_proof,str) or not tx.HEX128.fullmatch(local_proof) or not keys.verify(pub,local_transcript(row),bytes.fromhex(local_proof)):
            raise ValueError("shared settlement local signature")
        old=validate_evidence(row["body"],row["proof"],pins)
        if owner not in (old["source"],old["target"]) or old["id"] in ids or old["subject"] in subjects:
            raise ValueError("shared settlement duplicate or foreign subject")
        ids.add(old["id"]);subjects.add(old["subject"])
        previous=hashlib.sha256(tx.canonical(envelope)).hexdigest()
        rows.append(row)
    return rows,previous

def append(root,key,body,proof,pins,head,head_digest):
    value=validate_evidence(body,proof,pins)
    owner=wire.identity(keys.public_key(key))
    if owner not in (value["source"],value["target"]) or type(head) is not int or head<=0 or not wire.hex64(head_digest):
        raise ValueError("shared settlement local identity")
    root=keys.private_dir(root)
    lockfd=os.open(root/"ledger.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        st=os.fstat(lockfd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError("shared settlement lock")
        fcntl.flock(lockfd,fcntl.LOCK_EX)
        put_once(root,"owner.json",{"version":1,"owner":owner})
        rows,previous=read_chain(root,owner,pins)
        record={"version":1,"sequence":len(rows)+1,"previous":previous,"owner":owner,"head":head,
                "headDigest":head_digest,"body":body,"proof":proof}
        for existing in rows:
            old=existing["body"]["intent"]
            if old["id"]==value["id"]:
                for k in ("owner","head","headDigest","body","proof"):
                    if existing[k]!=record[k]: raise ValueError("shared settlement replay conflict")
                return existing
            if old["subject"]==value["subject"]:
                # Return migration is not modeled by this prototype.
                raise ValueError("shared settlement subject already recorded")
        if len(rows)>=MAX_RECORDS: raise ValueError("shared settlement ledger full")
        signature=keys.sign(key,local_transcript(record)).hex()
        envelope={"record":record,"localProof":signature}
        put_once(root,f"record-{len(rows)+1:08d}.json",envelope)
        return record
    finally: os.close(lockfd)


def checkpoint_transcript(body):
    return b"NeonOcean-SHARED-LEDGER-CHECKPOINT-V1\n"+hashlib.sha256(tx.canonical(body)).hexdigest().encode("ascii")

def checkpoint(root,key,pins):
    """Export a signed tip for retention outside this ledger's rollback domain."""
    owner=wire.identity(keys.public_key(key))
    rows,tip=read_chain(Path(root),owner,pins)
    body={"version":1,"owner":owner,"sequence":len(rows),"tip":tip}
    return {"body":body,"signature":keys.sign(key,checkpoint_transcript(body)).hex()}

def verify_checkpoint(root,owner,pins,witness):
    """Prove a retained signed prefix still exists; no restart authority."""
    if not isinstance(witness,dict) or set(witness)!={"body","signature"}:
        raise ValueError("shared settlement checkpoint")
    body=witness["body"];signature=witness["signature"]
    if not isinstance(body,dict) or set(body)!={"version","owner","sequence","tip"} or type(body["version"]) is not int or body["version"]!=1 or body["owner"]!=owner or type(body["sequence"]) is not int or not 0<=body["sequence"]<=MAX_RECORDS or not wire.hex64(body["tip"]):
        raise ValueError("shared settlement checkpoint body")
    pub=pins.get(owner)
    if not isinstance(pub,bytes) or wire.identity(pub)!=owner or not isinstance(signature,str) or not tx.HEX128.fullmatch(signature) or not keys.verify(pub,checkpoint_transcript(body),bytes.fromhex(signature)):
        raise ValueError("shared settlement checkpoint signature")
    root=Path(root);rows,tip=read_chain(root,owner,pins)
    sequence=body["sequence"]
    if len(rows)<sequence: raise ValueError("shared settlement truncated ledger")
    prefix="0"*64 if sequence==0 else hashlib.sha256(tx.canonical(private_read(root/f"record-{sequence:08d}.json"))).hexdigest()
    if prefix!=body["tip"]: raise ValueError("shared settlement checkpoint fork")
    return {"retainedSequence":sequence,"currentSequence":len(rows),"currentTip":tip,"resumeAllowed":False}
