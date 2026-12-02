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

def private_read(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>MAX_BYTES:
            raise ValueError("shared settlement evidence file")
        raw=f.read(MAX_BYTES+1)
    value=json.loads(raw)
    if len(raw)>MAX_BYTES or raw!=tx.canonical(value): raise ValueError("shared settlement canonical evidence")
    return value

def put_once(root,name,value):
    """Immutable publication: fsync before exclusive hard-link and directory sync."""
    root=Path(root)
    path=root/name
    raw=tx.canonical(value)
    if len(raw)>MAX_BYTES: raise ValueError("shared settlement evidence budget")
    fd,temp=tempfile.mkstemp(prefix=".pending-",dir=root)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(raw);f.flush();os.fsync(f.fileno())
        try: os.link(temp,path)
        except FileExistsError:
            if private_read(path)!=value: raise ValueError("shared settlement immutable conflict")
    finally:
        os.unlink(temp)
    sync_dir(root)
    return value

def statement(value,exported,imported):
    from .shared_offline_apply import verify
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

def append(root,owner,body,proof,pins,head,head_digest):
    value=validate_evidence(body,proof,pins)
    if owner not in (value["source"],value["target"]) or type(head) is not int or head<=0 or not wire.hex64(head_digest):
        raise ValueError("shared settlement local identity")
    root=keys.private_dir(root)
    # Root belongs to one owner. No mixing identities after a reboot.
    lockfd=os.open(root/"ledger.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        st=os.fstat(lockfd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError("shared settlement lock")
        fcntl.flock(lockfd,fcntl.LOCK_EX)
        put_once(root,"owner.json",{"version":1,"owner":owner})
        files=sorted(root.glob("record-*.json"))
        if len(files)>MAX_RECORDS: raise ValueError("shared settlement ledger capacity")
        previous="0"*64;existing=None
        for index,path in enumerate(files,1):
            if path.name!=f"record-{index:08d}.json": raise ValueError("shared settlement sequence gap")
            row=private_read(path)
            if not isinstance(row,dict) or set(row)!={"version","sequence","previous","owner","head","headDigest","body","proof"} or row["version"]!=1 or row["sequence"]!=index or row["previous"]!=previous or row["owner"]!=owner or type(row["head"]) is not int or row["head"]<=0 or not wire.hex64(row["headDigest"]):
                raise ValueError("shared settlement chain mismatch")
            old=validate_evidence(row["body"],row["proof"],pins)
            if owner not in (old["source"],old["target"]): raise ValueError("shared settlement foreign owner")
            if old["id"]==value["id"]:
                if existing is not None: raise ValueError("shared settlement duplicate record")
                existing=row
            previous=hashlib.sha256(tx.canonical(row)).hexdigest()
        record={"version":1,"sequence":len(files)+1,"previous":previous,"owner":owner,"head":head,
                "headDigest":head_digest,"body":body,"proof":proof}
        if existing is not None:
            for k in ("owner","head","headDigest","body","proof"):
                if existing[k]!=record[k]: raise ValueError("shared settlement replay conflict")
            return existing
        if len(files)>=MAX_RECORDS: raise ValueError("shared settlement ledger full")
        return put_once(root,f"record-{len(files)+1:08d}.json",record)
    finally: os.close(lockfd)
