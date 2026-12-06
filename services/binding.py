"""Local ownership registry and bounded pairing window. BlueZ authenticates the link.
No application passkey is transmitted or stored in SQLite.
"""
import secrets
import sqlite3
import time
import uuid
import re
from pathlib import Path

MAX_PHONES=4
WINDOW=120
MAX_ATTEMPTS=5

def identity(info):
    address=str(info.get("Address","")).upper()
    kind=str(info.get("AddressType",""))
    if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}",address) or kind not in ("public","random"):
        raise ValueError("invalid BlueZ identity")
    if not info.get("Connected") or not info.get("Paired") or not info.get("Bonded",True):
        raise ValueError("bond required")
    return kind+":"+address

class Binding:
    def __init__(self,root,clock=time.monotonic):
        root=Path(root)
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.db=sqlite3.connect(root/"binding.sqlite3")
        from .sqlite_budget import configure
        configure(self.db)
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            self.db.execute("CREATE TABLE IF NOT EXISTS phones(slot INTEGER PRIMARY KEY,identity TEXT UNIQUE NOT NULL,role INTEGER NOT NULL CHECK(role IN (1,2)))")
            self.db.execute("CREATE TABLE IF NOT EXISTS family_policy(identity TEXT PRIMARY KEY,feed INTEGER NOT NULL CHECK(feed IN (0,1)))")
            self.db.execute("CREATE TABLE IF NOT EXISTS creator_key(identity TEXT PRIMARY KEY,raw BLOB NOT NULL CHECK(length(raw)=32))")
            self.db.execute("INSERT OR IGNORE INTO meta VALUES('device_id',?)",(str(uuid.uuid4()),))
        self.device_id=uuid.UUID(self.db.execute("SELECT value FROM meta WHERE key='device_id'").fetchone()[0])
        self.clock=clock
        self.until=0
        self.candidate=None
        self.code=None
        self.attempts=0
        self.blocked_until=0
        if not self.phones():
            self.open()
    @property
    def name(self):
        return "NeonOcean-"+self.device_id.hex[-4:].upper()
    def phones(self):
        return self.db.execute("SELECT slot,identity,role FROM phones ORDER BY slot").fetchall()
    def members(self,key):
        if self.role(key)[1]!=2:
            raise ValueError("owner required")
        roles={row[0]:row[2] for row in self.phones()}
        return bytes([1]+[roles.get(i,0) for i in range(1,MAX_PHONES+1)])
    def role(self,key):
        row=self.db.execute("SELECT slot,role FROM phones WHERE identity=?",(key,)).fetchone()
        return row or (0,0)
    def allowed(self,key,service):
        role=self.role(key)[1]
        if role==2:
            return True
        if role!=1 or service.startswith(("scene_","ota_","software_","graphics_","ecology_")):
            return False
        return self.feeding_allowed(key) if service in ("control","stream") else True
    def feeding_allowed(self,key):
        role=self.role(key)[1]
        if role==2:
            return True
        if role!=1:
            return False
        row=self.db.execute("SELECT feed FROM family_policy WHERE identity=?",(key,)).fetchone()
        return bool(row[0]) if row else True
    def family(self,key):
        own,role=self.role(key)
        if not own:
            raise ValueError("bound phone required")
        flags=[0]*MAX_PHONES
        for slot,identity,kind in self.phones():
            if role==2 or slot==own:
                flags[slot-1]=3 if kind==2 else (2 if self.feeding_allowed(identity) else 1)
        return bytes([1]+flags)
    def set_family(self,actor,slot,feed):
        if self.role(actor)[1]!=2 or feed not in (0,1):
            raise ValueError("owner required")
        target=next((r for r in self.phones() if r[0]==slot and r[2]==1),None)
        if target is None:
            raise ValueError("member required")
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO family_policy VALUES(?,?)",(target[1],feed))
    def active(self):
        return self.clock()<self.until and self.clock()>=self.blocked_until
    def open(self):
        if self.active():
            return True
        if self.clock()<self.blocked_until or len(self.phones())>=MAX_PHONES:
            return False
        self.until=self.clock()+WINDOW
        self.candidate=None
        self.code=None
        self.attempts=0
        return True
    def close(self):
        self.until=0
        self.candidate=None
        self.code=None
    def expire(self):
        if not self.active() and self.candidate is not None:
            path=self.candidate
            self.close()
            return path
        return None
    def cancel(self,path=None):
        if path is None or self.candidate==path:
            self.candidate=None
            self.code=None
    def display(self,path,passkey):
        if not self.active() or self.candidate not in (None,path) or not 0<=passkey<=999999:
            return False
        if self.candidate is None:
            self.attempts+=1
            if self.attempts>MAX_ATTEMPTS:
                self.close()
                self.blocked_until=self.clock()+300
                return False
        self.candidate=path
        self.code=f"{passkey:06d}"
        return True
    def claim(self,path,key):
        existing=self.role(key)
        if existing[0]:
            return existing
        if not self.active() or self.candidate!=path or self.code is None:
            raise ValueError("fresh authenticated pairing required")
        rows=self.phones()
        if len(rows)>=MAX_PHONES:
            raise ValueError("capacity")
        slot=next(i for i in range(1,MAX_PHONES+1) if i not in {r[0] for r in rows})
        role=2 if not rows else 1
        with self.db:
            self.db.execute("INSERT INTO phones VALUES(?,?,?)",(slot,key,role))
        self.close()
        return slot,role
    def remove(self,actor,slot):
        own,role=self.role(actor)
        target=next((r for r in self.phones() if r[0]==slot),None)
        if not own or target is None or (slot!=own and role!=2):
            raise ValueError("not authorized")
        if target[2]==2:
            raise ValueError("owner requires local reset")
        with self.db:
            self.db.execute("DELETE FROM family_policy WHERE identity=?",(target[1],))
            self.db.execute("DELETE FROM phones WHERE slot=?",(slot,))
        return target[1]
    def creator_key(self,actor):
        if self.role(actor)[1]!=2:
            raise ValueError("owner required")
        row=self.db.execute("SELECT raw FROM creator_key WHERE identity=?",(actor,)).fetchone()
        return bytes(row[0]) if row else None
    def authorize_creator(self,actor,raw):
        if type(raw) is not bytes or len(raw)!=32 or raw==bytes(32):
            raise ValueError("invalid creator key")
        old=self.creator_key(actor)
        if old is not None and old!=raw:
            raise ValueError("revoke existing creator key first")
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO creator_key VALUES(?,?)",(actor,raw))
    def revoke_creator(self,actor):
        self.creator_key(actor)
        with self.db:
            self.db.execute("DELETE FROM creator_key WHERE identity=?",(actor,))
    def reset(self):
        keys=[r[1] for r in self.phones()]
        with self.db:
            self.db.execute("DELETE FROM creator_key")
            self.db.execute("DELETE FROM family_policy")
            self.db.execute("DELETE FROM phones")
        self.close()
        self.blocked_until=0
        self.open()
        return keys
    def info(self):
        return bytes([1,int(self.active()),len(self.phones()),MAX_PHONES])+self.device_id.bytes
    def screen(self):
        return {"name":self.name,"open":self.active(),"code":self.code if self.active() else None,
                "remaining":max(0,int(self.until-self.clock())) if self.active() else 0,"count":len(self.phones())}
