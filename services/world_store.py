"""SQLite world snapshots, durable transactions and offline maintenance.

Only the aquarium process writes live snapshots; stop it before restore/reset.
"""
import argparse
import hashlib
import fcntl
import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from .neonpack import canonical, strict_json, atomic_json

SCHEMA=2
MAX_BYTES=16*1024*1024
RETAIN=3

def validate(data):
    if not isinstance(data,dict) or data.get("schemaVersion")!=1:
        raise ValueError("snapshot schema")
    for k in ("world","life","ecology","territory","social","scene"):
        if not isinstance(data.get(k),dict):
            raise ValueError("missing "+k)
    w,l,e,t,s=(data[k] for k in ("world","life","ecology","territory","social"))
    for obj,key,limit,kind in ((w,"creatures",100,list),(w,"foods",180,list),(l,"lineage",4096,dict),(l,"events",512,list),(l,"pairs",100,list),(l,"broods",100,list),(e,"detritus",96,list),(t,"sites",64,list),(s,"relations",768,dict)):
        value=obj.get(key)
        if not isinstance(value,kind) or len(value)>limit:
            raise ValueError("invalid "+key)
    ids=[c.get("uuid") for c in w["creatures"]]
    if any(not isinstance(uid,str) or len(uid)!=36 or uid not in l["lineage"] for uid in ids) or len(set(ids))!=len(ids):
        raise ValueError("invalid creature identity")
    if any(type(x.get("count")) not in (int,float) or x["count"]<1 or x["count"]!=int(x["count"]) for x in l["pairs"]+l["broods"]):
        raise ValueError("invalid brood reservation")
    reserved=sum(x["count"] for x in l["pairs"]+l["broods"])
    if reserved<0 or len(ids)+reserved>100 or len(l["lineage"])+reserved>4096:
        raise ValueError("reserved capacity")
    raw=canonical(data)
    if len(raw)>MAX_BYTES:
        raise ValueError("snapshot too large")
    return raw

class WorldStore:
    def __init__(self,root,readonly=False):
        self.root=Path(root)
        self.path=self.root/"world.sqlite3"
        if readonly:
            self.db=sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro",uri=True,timeout=.08)
            self.db.execute("PRAGMA query_only=ON")
            return
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.db=sqlite3.connect(self.path,timeout=5)
        try:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("PRAGMA busy_timeout=5000")
            self.migrate()
        except Exception:
            self.db.close()
            raise
    def migrate(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            version=self.db.execute("PRAGMA user_version").fetchone()[0]
            if version>SCHEMA:
                raise ValueError("database newer than engine")
            if version==0:
                self.db.execute("CREATE TABLE snapshots(id INTEGER PRIMARY KEY AUTOINCREMENT, saved_at REAL NOT NULL, payload BLOB NOT NULL, digest TEXT NOT NULL)")
                version=1
            if version==1:
                self.db.execute("CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
                version=2
            self.db.execute("PRAGMA user_version="+str(version))
    def close(self):
        self.db.close()
    def save(self,data,now=None):
        raw=validate(data)
        digest=hashlib.sha256(raw).hexdigest()
        now=time.time() if now is None else now
        with self.db:
            cur=self.db.execute("INSERT INTO snapshots(saved_at,payload,digest) VALUES(?,?,?)",(now,raw,digest))
            self.db.execute("DELETE FROM snapshots WHERE id NOT IN (SELECT id FROM snapshots ORDER BY id DESC LIMIT ?)",(RETAIN,))
            self.db.execute("INSERT OR REPLACE INTO metadata VALUES('last_snapshot',?)",(str(cur.lastrowid),))
        return cur.lastrowid
    def automatic_backup(self):
        last=self.db.execute("SELECT value FROM metadata WHERE key='last_backup'").fetchone()
        now=time.time()
        if last and now-float(last[0])<900:
            return
        directory=self.root/"backups"
        directory.mkdir(exist_ok=True,mode=0o700)
        self.backup(directory/("auto-"+str(time.time_ns())+".sqlite3"))
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO metadata VALUES('last_backup',?)",(str(now),))
        for old in sorted(directory.glob("auto-*.sqlite3"),reverse=True)[3:]:
            old.unlink()
    def load(self):
        rows=self.db.execute("SELECT id,saved_at,payload,digest FROM snapshots ORDER BY id DESC LIMIT 3").fetchall()
        for sid,stamp,raw,digest in rows:
            try:
                if len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=digest:
                    continue
                data=strict_json(raw)
                validate(data)
                return {"snapshotId":sid,"savedAt":stamp,"recovered":sid!=rows[0][0],"data":data}
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
                continue
        if rows:
            raise ValueError("no valid snapshot; refusing to overwrite")
        return {}
    def backup(self,dest):
        dest=Path(dest)
        if dest.exists():
            raise ValueError("backup already exists")
        dest.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(dest) as target:
            self.db.backup(target)
        os.chmod(dest,0o600)
        return str(dest)
    def restore(self,source):
        source=Path(source).resolve()
        if source==self.path.resolve():
            raise ValueError("backup must differ from live database")
        with sqlite3.connect(source.as_uri()+"?mode=ro",uri=True) as db:
            rows=db.execute("SELECT payload,digest FROM snapshots ORDER BY id DESC").fetchall()
        for raw,digest in rows:
            if len(raw)<=MAX_BYTES and hashlib.sha256(raw).hexdigest()==digest:
                data=strict_json(raw)
                validate(data)
                return self.save(data)
        raise ValueError("no valid backup snapshot")
    def reset(self):
        with self.db:
            self.db.execute("DELETE FROM snapshots")
            self.db.execute("DELETE FROM metadata")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",required=True)
    sub=p.add_subparsers(dest="op",required=True)
    for op in ("save","load","backup","restore"):
        q=sub.add_parser(op)
        q.add_argument("file")
        if op=="restore":
            q.add_argument("--confirm-stopped",action="store_true",required=True)
    q=sub.add_parser("reset")
    q.add_argument("--confirm-stopped",action="store_true",required=True)
    q.add_argument("--confirm",choices=["DELETE_WORLD"],required=True)
    args=p.parse_args()
    lock=None
    if args.op in ("restore","reset"):
        root=Path(args.root)
        root.mkdir(parents=True,exist_ok=True,mode=0o700)
        lock=(root/"engine.lock").open("a")
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    store=WorldStore(args.root)
    try:
        if args.op=="save":
            path=Path(args.file)
            if path.stat().st_size>MAX_BYTES:
                raise ValueError("snapshot too large")
            print(store.save(strict_json(path.read_bytes())))
            try:
                store.automatic_backup()
            except (OSError,sqlite3.Error,ValueError) as exc:
                print("automatic backup failed: "+str(exc),file=sys.stderr)
        elif args.op=="load":
            atomic_json(Path(args.file),store.load())
        elif args.op=="backup":
            print(store.backup(args.file))
        elif args.op=="restore":
            store.backup(store.root/("before-restore-"+str(time.time_ns())+".sqlite3"))
            print(store.restore(args.file))
        else:
            store.backup(store.root/("before-reset-"+str(time.time_ns())+".sqlite3"))
            store.reset()
    finally:
        store.close()
        if lock is not None:
            lock.close()
if __name__=="__main__":
    main()
