"""Offline REHEARSAL ONLY. Operates on validated copies, never WorldStore.

Each lab endpoint has its own SQLite DB and local key. Source debit is
durable before its export receipt is returned; destination credit requires
that receipt. No timeout can recreate a debited subject. This is not a
production transport, distributed engine reservation or backup fence.
"""
import hashlib
import json
import os
import sqlite3
import stat
from contextlib import contextmanager
from . import shared_transaction as tx, shared_identity as keys, shared_contract as wire
from .shared_transfer_plan import hash_snapshot, totals, mass, close, POOLS
from .world_store import validate

MAX_LAB_HISTORY=64
MAX_LAB_STAGED_BYTES=32*1024*1024

class Lab:
    def __init__(self,root,key,pins,initial):
        root=keys.private_dir(root)
        self.key=key;self.pins=dict(pins);self.local=wire.identity(keys.public_key(key))
        if self.pins.get(self.local)!=keys.public_key(key): raise ValueError("lab identity")
        path=root/"shared-transfer-lab.sqlite3"
        fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        try:
            s=os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077 or s.st_nlink!=1:
                raise ValueError("lab database permissions")
        finally: os.close(fd)
        self.db=sqlite3.connect(path,timeout=2,isolation_level=None)
        try:
            self.db.execute("PRAGMA journal_mode=DELETE")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("CREATE TABLE IF NOT EXISTS head(singleton INTEGER PRIMARY KEY CHECK(singleton=1),owner TEXT,body BLOB,digest TEXT)")
            self.db.execute("""CREATE TABLE IF NOT EXISTS transfer(
                id TEXT PRIMARY KEY,intent BLOB NOT NULL,manifest BLOB NOT NULL,
                after_body BLOB NOT NULL,phase TEXT NOT NULL,receipt TEXT,
                CHECK(phase IN ('prepared','debited','credited','settled','aborted')))""")
            self.db.execute("CREATE TABLE IF NOT EXISTS evidence(id TEXT,phase TEXT,proof TEXT NOT NULL,PRIMARY KEY(id,phase))")
            with self.atomic():
                row=self.db.execute("SELECT owner FROM head WHERE singleton=1").fetchone()
                if row is None:
                    if initial is None: raise ValueError("lab initial snapshot required")
                    self._head(initial)
                elif row[0]!=self.local: raise ValueError("lab owner mismatch")
                elif initial is not None: raise ValueError("lab already exists; never reseed")
        except BaseException: self.db.close();raise
    @contextmanager
    def atomic(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback();raise
    def close(self): self.db.close()
    def _head(self,data):
        raw=validate(data)
        self.db.execute("INSERT OR REPLACE INTO head VALUES(1,?,?,?)",(self.local,raw,hashlib.sha256(raw).hexdigest()))
    def head(self):
        row=self.db.execute("SELECT owner,body,digest FROM head WHERE singleton=1").fetchone()
        if not row or row[0]!=self.local or hashlib.sha256(row[1]).hexdigest()!=row[2]:
            raise ValueError("lab head corrupt")
        data=json.loads(row[1]);validate(data)
        return data
    def _record(self,id):
        row=self.db.execute("SELECT intent,manifest,after_body,phase,receipt FROM transfer WHERE id=?",(id,)).fetchone()
        if row is None: raise ValueError("lab missing transfer")
        value=tx.intent(json.loads(row[0]));manifest=json.loads(row[1]);after=json.loads(row[2])
        if value["id"]!=id or self.local not in (value["source"],value["target"]) or hashlib.sha256(tx.canonical(manifest)).hexdigest()!=value["payloadDigest"]:
            raise ValueError("lab intent corrupt")
        side="source" if self.local==value["source"] else "target"
        if hash_snapshot(after)!=manifest[side+"After"]: raise ValueError("lab staged snapshot corrupt")
        proof=self.db.execute("SELECT proof FROM evidence WHERE id=? AND phase='prepare'",(id,)).fetchone()
        if proof is None: raise ValueError("lab missing prepare proof")
        tx.verify(value,"prepare",proof[0],self.pins)
        return value,manifest,after,row[3],row[4],side
    def _sign(self,value,phase):
        raw=keys.sign(self.key,tx.transcript(value,phase)).hex()
        tx.verify(value,phase,raw,self.pins)
        return raw
    def _remember(self,value,phase,proof):
        tx.verify(value,phase,proof,self.pins)
        old=self.db.execute("SELECT proof FROM evidence WHERE id=? AND phase=?",(value["id"],phase)).fetchone()
        if old and old[0]!=proof: raise ValueError("lab evidence conflict")
        self.db.execute("INSERT OR IGNORE INTO evidence VALUES(?,?,?)",(value["id"],phase,proof))
    def stage(self,plan,source_prepare):
        if not isinstance(plan,dict) or plan.get("candidate") is not True or plan.get("ecologyWrites") is not False:
            raise ValueError("lab requires dry-run plan")
        value=tx.intent(plan["intent"]);manifest=plan["manifest"]
        if set(manifest)!={"version","sourceBefore","targetBefore","sourceAfter","targetAfter","moved","beforeMass","afterMass"} or manifest["version"]!=1 or hashlib.sha256(tx.canonical(manifest)).hexdigest()!=value["payloadDigest"]:
            raise ValueError("lab manifest binding")
        if self.local not in (value["source"],value["target"]): raise ValueError("lab not a participant")
        tx.verify(value,"prepare",source_prepare,self.pins)
        for side in ("source","target"):
            if hash_snapshot(plan[side+"After"])!=manifest[side+"After"]: raise ValueError("lab after hash")
        side="source" if self.local==value["source"] else "target"
        after=plan[side+"After"]
        with self.atomic():
            old=self.db.execute("SELECT phase FROM transfer WHERE id=?",(value["id"],)).fetchone()
            if old:
                known,_,_,phase,receipt,_=self._record(value["id"])
                if known!=value: raise ValueError("lab conflicting ID")
                return phase
            if self.db.execute("SELECT 1 FROM transfer WHERE phase IN ('prepared','debited')").fetchone():
                raise ValueError("lab in-flight quota")
            count,size=self.db.execute("SELECT COUNT(*),COALESCE(SUM(length(after_body)),0) FROM transfer").fetchone()
            after_raw=validate(after)
            if count>=MAX_LAB_HISTORY or size+len(after_raw)>MAX_LAB_STAGED_BYTES: raise ValueError("lab history capacity")
            before=self.head()
            if hash_snapshot(before)!=manifest[side+"Before"]: raise ValueError("lab stale head")
            # The planner is local to this rehearsal; a signed source cannot
            # arbitrarily change a destination copy in production.
            ids={c["uuid"] for c in before["world"]["creatures"]}
            incoming={c["uuid"] for c in after["world"]["creatures"]}
            uid=value["subject"]
            if side=="source":
                if uid not in ids or incoming!=ids-{uid}: raise ValueError("lab debit population")
            elif uid in ids or incoming!=ids|{uid}: raise ValueError("lab credit population")
            self.db.execute("INSERT INTO transfer VALUES(?,?,?,?,?,NULL)",(value["id"],tx.canonical(value),tx.canonical(manifest),after_raw,"prepared"))
            self._remember(value,"prepare",source_prepare)
            return "prepared"
    def prepared(self,id):
        with self.atomic():
            value,_,_,phase,_,side=self._record(id)
            if side!="target" or phase not in ("prepared","credited"): raise ValueError("lab target not prepared")
            receipt=self._sign(value,"prepared")
            self._remember(value,"prepared",receipt)
            return receipt
    def debit(self,id,target_prepared,source_commit):
        with self.atomic():
            value,m,after,phase,receipt,side=self._record(id)
            if side!="source": raise ValueError("lab debit role")
            self._remember(value,"prepared",target_prepared);self._remember(value,"commit",source_commit)
            if phase in ("debited","settled"):
                tx.verify(value,"exported",receipt,self.pins);return receipt
            if phase!="prepared" or hash_snapshot(self.head())!=m["sourceBefore"]: raise ValueError("lab debit fence")
            receipt=self._sign(value,"exported")
            self._remember(value,"exported",receipt)
            self._head(after)
            self.db.execute("UPDATE transfer SET phase='debited',receipt=? WHERE id=?",(receipt,id))
            return receipt
    def credit(self,id,source_export,source_commit):
        with self.atomic():
            value,m,after,phase,receipt,side=self._record(id)
            if side!="target": raise ValueError("lab credit role")
            self._remember(value,"exported",source_export);self._remember(value,"commit",source_commit)
            if phase=="credited":
                tx.verify(value,"imported",receipt,self.pins);return receipt
            if phase!="prepared" or hash_snapshot(self.head())!=m["targetBefore"]: raise ValueError("lab credit fence")
            receipt=self._sign(value,"imported")
            self._remember(value,"imported",receipt)
            self._head(after)
            self.db.execute("UPDATE transfer SET phase='credited',receipt=? WHERE id=?",(receipt,id))
            return receipt
    def settle(self,id,target_import):
        with self.atomic():
            value,_,_,phase,_,side=self._record(id)
            if side!="source" or phase not in ("debited","settled"): raise ValueError("lab settle fence")
            self._remember(value,"imported",target_import)
            self.db.execute("UPDATE transfer SET phase='settled' WHERE id=?",(id,))
            return "settled"
    def abort_source(self,id):
        with self.atomic():
            value,_,_,phase,_,side=self._record(id)
            if side!="source" or phase not in ("prepared","aborted"): raise ValueError("lab cannot abort applied debit")
            proof=self._sign(value,"abort")
            self._remember(value,"abort",proof)
            self.db.execute("UPDATE transfer SET phase='aborted' WHERE id=?",(id,))
            return proof
    def abort_target(self,id,source_abort):
        with self.atomic():
            value,_,_,phase,_,side=self._record(id)
            if side!="target" or phase not in ("prepared","aborted"): raise ValueError("lab cannot abort applied credit")
            self._remember(value,"abort",source_abort)
            self.db.execute("UPDATE transfer SET phase='aborted' WHERE id=?",(id,))
            return "aborted"
    def status(self,id):
        value,m,_,phase,_,side=self._record(id)
        return {"phase":phase,"side":side,"subject":value["subject"],"mass":m["moved"],
                "labOnly":True,"productionApplied":False}


def audit_pair(source,target,id):
    """Offline exact-head audit of one rehearsed transfer, not production reconciliation.
    Both lab processes must be stopped except the caller; no concurrent writes.
    """
    a,m,_,ap,ar,aside=source._record(id)
    b,n,_,bp,br,bside=target._record(id)
    if aside!="source" or bside!="target" or a!=b or m!=n:
        raise ValueError("lab audit identity conflict")
    allowed={"prepared":{"prepared"},"aborted":{"prepared","aborted"},
             "debited":{"prepared","credited"},"settled":{"credited"}}
    if bp not in allowed.get(ap,set()):
        raise ValueError("lab audit phase conflict")
    def evidence(lab,phase):
        row=lab.db.execute("SELECT proof FROM evidence WHERE id=? AND phase=?",(id,phase)).fetchone()
        if row is None: raise ValueError("lab audit missing "+phase)
        tx.verify(a,phase,row[0],lab.pins)
        return row[0]
    for lab in (source,target): evidence(lab,"prepare")
    if ap in ("debited","settled"):
        for phase in ("prepared","commit","exported"): evidence(source,phase)
        if evidence(source,"exported")!=ar: raise ValueError("lab source receipt conflict")
    if bp=="credited":
        for phase in ("prepared","commit","exported","imported"): evidence(target,phase)
        if evidence(target,"exported")!=ar or evidence(target,"imported")!=br: raise ValueError("lab target receipt conflict")
    if ap=="settled" and evidence(source,"imported")!=br: raise ValueError("lab settlement receipt conflict")
    if ap=="aborted":
        proof=evidence(source,"abort")
        if bp=="aborted" and evidence(target,"abort")!=proof: raise ValueError("lab abort receipt conflict")
    x,y=source.head(),target.head()
    source_debited=ap in ("debited","settled");target_credited=bp=="credited"
    for side,head,changed in (("source",x,source_debited),("target",y,target_credited)):
        phase="After" if changed else "Before"
        if hash_snapshot(head)!=m[side+phase] or totals(head)!=m[phase.lower()+"Mass"][side]:
            raise ValueError("lab audit head changed")
    uid=a["subject"]
    local=sum(c["uuid"]==uid for c in x["world"]["creatures"])
    remote=sum(c["uuid"]==uid for c in y["world"]["creatures"])
    transit=int(source_debited and not target_credited)
    if local+remote+transit!=1: raise ValueError("lab audit duplicate or lost subject")
    current=totals(x);other=totals(y)
    held={}
    for pool in POOLS:
        held[pool]=mass(m["moved"][pool])*transit
        expected=mass(m["beforeMass"]["source"][pool])+mass(m["beforeMass"]["target"][pool])
        if not close(current[pool]+other[pool]+held[pool],expected):
            raise ValueError("lab audit mass discrepancy "+pool)
    return {"source":ap,"target":bp,"liveCopies":local+remote,"inTransit":transit,
            "heldMass":held,"conserved":True,"labOnly":True,"productionApplied":False}
