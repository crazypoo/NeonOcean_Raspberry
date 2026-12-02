"""Offline transaction protocol foundation; not a migration executor.

The journal records intent and decision evidence only. It never changes a
world, creature, resource pool or ecological ownership. A COMMIT decision
is not an applied ownership transfer. Production peers cannot invoke it.
"""
import hashlib
import json
import os
import stat
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from . import shared_contract as wire, shared_identity as identity
from .scale_roster import UUID, ID

MAX_ROWS=4096
MAX_UNRESOLVED=32
MAX_REV=2**53-1
HEX128=re.compile(r"[0-9a-f]{128}\Z")
FIELDS={"version","kind","id","source","target","sourceEpoch","targetEpoch","sourceRevision","targetRevision","subject","species","payloadDigest"}
DECISIONS=("commit","abort")

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")

def intent(value):
    if not isinstance(value,dict) or set(value)!=FIELDS or type(value["version"]) is not int or value["version"]!=1 or value["kind"]!="migration_intent":
        raise ValueError("shared transaction schema")
    for k in ("id","source","target","sourceEpoch","targetEpoch","payloadDigest"):
        if not wire.hex64(value[k]): raise ValueError("shared transaction identity")
    if value["source"]==value["target"]: raise ValueError("shared same owner")
    for k in ("sourceRevision","targetRevision"):
        if type(value[k]) is not int or not 1<=value[k]<=MAX_REV: raise ValueError("shared transaction revision")
    if not isinstance(value["subject"],str) or not UUID.fullmatch(value["subject"]) or not isinstance(value["species"],str) or not ID.fullmatch(value["species"]):
        raise ValueError("shared transaction subject")
    return dict(value)

def digest(value):
    return hashlib.sha256(canonical(intent(value))).hexdigest()

def transcript(value,phase):
    if phase not in ("prepare","prepared","exported","imported",*DECISIONS): raise ValueError("shared transaction phase")
    return b"NeonOcean-SHARED-TX-V1\n"+phase.encode("ascii")+b"\n"+digest(value).encode("ascii")

def verify(value,phase,signature,pins):
    owner=value["target"] if phase in ("prepared","imported") else value["source"]
    if not isinstance(signature,str) or not HEX128.fullmatch(signature) or not isinstance(pins,dict):
        raise ValueError("shared transaction signature")
    pub=pins.get(owner)
    if not isinstance(pub,bytes) or len(pub)!=32 or wire.identity(pub)!=owner or not identity.verify(pub,transcript(value,phase),bytes.fromhex(signature)):
        raise ValueError("shared transaction proof")

class Journal:
    def __init__(self,root,pins,local):
        if not wire.hex64(local) or not isinstance(pins,dict) or not 1<=len(pins)<=wire.MAX_PEERS+1: raise ValueError("shared journal trust")
        self.root=identity.private_dir(root)
        self.local=local;self.pins=dict(pins)
        path=self.root/"shared-transactions-v1.sqlite3"
        fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        try:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
                raise ValueError("shared journal path")
        finally: os.close(fd)
        self.db=sqlite3.connect(path,timeout=2,isolation_level=None)
        try:
            self.db.execute("PRAGMA journal_mode=DELETE")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("PRAGMA busy_timeout=2000")
            self.db.execute("""CREATE TABLE IF NOT EXISTS intents(
                id TEXT PRIMARY KEY,digest TEXT NOT NULL,subject TEXT NOT NULL,
                source TEXT NOT NULL,target TEXT NOT NULL,body BLOB NOT NULL,
                prepare TEXT NOT NULL,prepared TEXT,decision TEXT,
                decision_proof TEXT,CHECK(decision IN ('commit','abort') OR decision IS NULL))""")
            self.db.execute("CREATE INDEX IF NOT EXISTS pending_subject ON intents(source,subject,decision)")
        except Exception:
            self.db.close();raise
    def close(self): self.db.close()
    @contextmanager
    def atomic(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback();raise
    def _row(self,txid):
        if not wire.hex64(txid): raise ValueError("shared transaction ID")
        row=self.db.execute("SELECT digest,body,prepare,prepared,decision,decision_proof,subject,source,target FROM intents WHERE id=?",(txid,)).fetchone()
        if row is None: return None
        value=intent(json.loads(row[1]))
        if (value["id"]!=txid or digest(value)!=row[0] or canonical(value)!=row[1]
                or (value["subject"],value["source"],value["target"])!=row[6:9]
                or self.local not in (value["source"],value["target"])):
            raise ValueError("shared journal persisted identity mismatch")
        verify(value,"prepare",row[2],self.pins)
        if row[3] is not None: verify(value,"prepared",row[3],self.pins)
        if row[4] is not None:
            if row[4] not in DECISIONS or (row[4]=="commit" and row[3] is None):
                raise ValueError("shared journal persisted decision")
            verify(value,row[4],row[5],self.pins)
        elif row[5] is not None: raise ValueError("shared journal orphan decision proof")
        return row[:6]
    def _scope(self,value,local_epoch,local_revision):
        role="source" if self.local==value["source"] else "target" if self.local==value["target"] else None
        if role is None or value[role+"Epoch"]!=local_epoch or value[role+"Revision"]!=local_revision:
            raise ValueError("shared journal local activation or revision")
    def prepare(self,value,signature,*,local_epoch,local_revision):
        value=intent(value)
        self._scope(value,local_epoch,local_revision)
        verify(value,"prepare",signature,self.pins)
        mark=digest(value)
        with self.atomic():
            old=self._row(value["id"])
            if old:
                if old[0]!=mark or old[2]!=signature: raise ValueError("shared transaction ID conflict")
                return old[4] or ("prepared" if old[3] else "prepare")
            # Verify the bounded persisted set before trusting its capacity
            # or subject-reservation indexes. A corrupted index or forged
            # abort must never release an existing reservation.
            audited=self.audit()
            total=len(audited)
            pending=sum(r["state"]!="abort" for r in audited)
            # COMMIT remains reserved until an eventual authoritative apply
            # protocol exists. Never evict or time out ambiguous decisions.
            if total>=MAX_ROWS or pending>=MAX_UNRESOLVED: raise ValueError("shared transaction capacity")
            if self.db.execute("SELECT 1 FROM intents WHERE source=? AND subject=? AND (decision IS NULL OR decision='commit')",(value["source"],value["subject"])).fetchone():
                raise ValueError("shared subject reserved")
            self.db.execute("INSERT INTO intents(id,digest,subject,source,target,body,prepare) VALUES(?,?,?,?,?,?,?)",
                            (value["id"],mark,value["subject"],value["source"],value["target"],canonical(value),signature))
            return "prepare"
    def acknowledge(self,txid,signature):
        with self.atomic():
            old=self._row(txid)
            if old is None: raise ValueError("shared unknown transaction")
            value=intent(json.loads(old[1]))
            verify(value,"prepared",signature,self.pins)
            if old[4]=="abort": raise ValueError("shared aborted transaction")
            if old[3] and old[3]!=signature: raise ValueError("shared prepare receipt conflict")
            if not old[3]:
                self.db.execute("UPDATE intents SET prepared=? WHERE id=?",(signature,txid))
            return old[4] or "prepared"
    def decide(self,txid,decision,signature):
        if decision not in DECISIONS: raise ValueError("shared decision")
        with self.atomic():
            old=self._row(txid)
            if old is None: raise ValueError("shared unknown transaction")
            value=intent(json.loads(old[1]))
            verify(value,decision,signature,self.pins)
            if old[4]:
                if old[4]!=decision or old[5]!=signature: raise ValueError("shared terminal decision conflict")
                return decision
            if decision=="commit" and old[3] is None: raise ValueError("shared missing target prepare receipt")
            self.db.execute("UPDATE intents SET decision=?,decision_proof=? WHERE id=?",(decision,signature,txid))
            return decision
    def evidence(self,txid):
        """Return authenticated phase evidence for an existing intent only."""
        if not wire.hex64(txid): raise ValueError("shared transaction ID")
        row=self._row(txid)
        if row is None: return None
        value=intent(json.loads(row[1]))
        return {"intent":value,"prepare":row[2],"prepared":row[3],"decision":row[4],"decisionProof":row[5]}

    def reconcile(self,peer,packet):
        """Merge only signed evidence for an already-known intent.
        Never create a reservation, infer a decision, or apply ecology."""
        if not isinstance(packet,dict) or set(packet)!={"intent","prepare","prepared","decision","decisionProof"}:
            raise ValueError("shared recovery envelope")
        value=intent(packet["intent"])
        if self.local not in (value["source"],value["target"]) or peer==self.local or peer not in (value["source"],value["target"]):
            raise ValueError("shared recovery peer")
        verify(value,"prepare",packet["prepare"],self.pins)
        receipt=packet["prepared"];decision=packet["decision"];proof=packet["decisionProof"]
        if receipt is not None: verify(value,"prepared",receipt,self.pins)
        if decision is not None:
            if decision not in DECISIONS or (decision=="commit" and receipt is None): raise ValueError("shared recovery decision")
            verify(value,decision,proof,self.pins)
        elif proof is not None: raise ValueError("shared recovery orphan proof")
        with self.atomic():
            row=self._row(value["id"])
            if row is None or row[0]!=digest(value) or row[2]!=packet["prepare"]:
                raise ValueError("shared recovery unknown or conflicting intent")
            if row[3] is not None and receipt is not None and row[3]!=receipt: raise ValueError("shared recovery receipt conflict")
            if row[4] is not None and decision is not None and (row[4]!=decision or row[5]!=proof):
                raise ValueError("shared recovery terminal conflict")
            # Never advance an aborted record back to prepared.
            if row[4]=="abort" and row[3] is None and receipt is not None: raise ValueError("shared recovery aborted intent")
            combined_receipt=row[3] or receipt
            combined_decision=row[4] or decision
            combined_proof=row[5] or proof
            self.db.execute("UPDATE intents SET prepared=?,decision=?,decision_proof=? WHERE id=?",
                            (combined_receipt,combined_decision,combined_proof,value["id"]))
            return {"state":combined_decision or ("prepared" if combined_receipt else "prepare"),"applied":False}

    def unresolved(self):
        # COMMIT is never reported as applied. Only a signed abort resolves
        # this journal's reserved intent, not an engine reservation.
        return [r for r in self.audit() if r["state"]!="abort"]
    def audit(self):
        ids=self.db.execute("SELECT id FROM intents ORDER BY id LIMIT ?",(MAX_ROWS+1,)).fetchall()
        if len(ids)>MAX_ROWS: raise ValueError("shared journal capacity")
        result=[];reserved=set()
        for (txid,) in ids:
            row=self._row(txid)
            if row is None: raise ValueError("shared journal missing row")
            value=intent(json.loads(row[1]))
            state=row[4] or ("prepared" if row[3] is not None else "prepare")
            if state!="abort":
                subject=(value["source"],value["subject"])
                if subject in reserved: raise ValueError("shared duplicate subject reservation")
                reserved.add(subject)
                if len(reserved)>MAX_UNRESOLVED: raise ValueError("shared journal pending capacity")
            result.append({"id":txid,"digest":row[0],"state":state,"applied":False})
        return result
