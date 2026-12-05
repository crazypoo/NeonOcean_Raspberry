"""Default-on development runtime admission with explicit diagnostic opt-out.

The existing memory, disk, world-lock, managed-release and incompatible-mode
guards remain mandatory. This module never changes the release capacity gate.
"""
import fcntl
import json
import math
import os
import secrets
import shutil
import sqlite3
import time
from pathlib import Path
from .memory_pressure import read_meminfo
from services.neonpack import atomic_json, sync_dir
from services.world_store import WorldStore

def background_enabled(env):
    return (env.get("NEONOCEAN_BACKGROUND_EXPERIMENT","1")!="0"
            and env.get("NEONOCEAN_MANAGED_RELEASE")!="1"
            and not env.get("NEONOCEAN_RELEASE_ROOT")
            and env.get("NEONOCEAN_AUTO_MIGRATION")!="1"
            and env.get("NEONOCEAN_LIVE_MIGRATION")!="1"
            and env.get("NEONOCEAN_ASYNC_SIM")!="1"
            and env.get("NEONOCEAN_SHARED")!="1")

class BackgroundAdmission:
    def __init__(self,worlds,active,env,runtime):
        self.worlds=worlds
        self.active=active
        self.env=env
        self.runtime=Path(runtime)
        self.session=secrets.token_hex(16)
        self.locks={}
        self.roots={}
        self.opening={}
        self.env.pop("NEONOCEAN_BACKGROUND_SESSION",None)
        self.env.pop("NEONOCEAN_BACKGROUND_IDS",None)
        self.enabled=worlds is not None and background_enabled(env)
        self.pressure=False
        self.recovery=0
        self.next_admit=0.0
        self.repair_attempts=set()

    def acquire(self):
        if not self.enabled: return
        # Advertise the same session to both children, even with zero admitted worlds.
        self.env["NEONOCEAN_BACKGROUND_SESSION"]=self.session
        self._reserve()
        self.env["NEONOCEAN_BACKGROUND_IDS"]=",".join(sorted(self.roots))
        self.publish(allow_admit=False)

    def _exact_repair(self,key,root):
        # Called only while supervisor, manifest and this world's engine lock
        # are held. At most one attempt per world per process session.
        if self.env.get("NEONOCEAN_BACKGROUND_AUTO_REPAIR")!="1" or key in self.repair_attempts:
            return {}
        if not self.enabled or not background_enabled(self.env):
            return {}
        self.repair_attempts.add(key)
        # Preflight on read-only connection before any database modification.
        store=WorldStore(root,readonly=True)
        try:
            head=store.db.execute("SELECT MAX(id) FROM snapshots").fetchone()[0]
            store.exact_head_repair_candidate(head)
        finally: store.close()
        # Budget both the database backup and the repair transaction.
        size=(root/"world.sqlite3").stat().st_size
        wal=root/"world.sqlite3-wal"
        size+=wal.stat().st_size if wal.is_file() else 0
        if shutil.disk_usage(root).free<256*1024*1024+2*size:
            raise ValueError("insufficient space for exact repair backup")
        store=WorldStore(root)
        try:
            backup=Path(store.backup(root/"backups"/("before-background-repair-"+str(time.time_ns())+".sqlite3")))
            with backup.open("rb") as stream: os.fsync(stream.fileno())
            sync_dir(backup.parent)
            sync_dir(root)
            store.repair_head_payload(head)
            snapshot=store.load()
            if snapshot.get("snapshotId")!=head or snapshot.get("headSnapshotId")!=head:
                raise ValueError("exact repair verification failed")
            return snapshot
        finally: store.close()

    def _reserve(self):
        if not self.enabled or self.roots or self.pressure: return
        with self.worlds.locked():
            state=self.worlds.read()
            if state["active"]!=self.active or state.get("pending") or (state.get("last") or {}).get("state")=="activating": return
            mem=read_meminfo()
            if mem.get("MemAvailable",0)<512*1024 or shutil.disk_usage(self.worlds.root).free<256*1024*1024: return
            # Conservative development cap: one additional context, even on larger boards.
            for key,row in sorted(state["worlds"].items()):
                if key==self.active or row.get("backgroundPolicy")!="continue": continue
                root=self.worlds.world_root(key)
                if not (root/"world.sqlite3").is_file(): continue
                handle=None
                try:
                    handle=(root/"engine.lock").open("a")
                    fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    from services.shared_world_fence import require_startable
                    require_startable(root)
                    try: snapshot=self.worlds.snapshot(key)
                    except (ValueError,sqlite3.Error): snapshot={}
                    if not snapshot or snapshot["snapshotId"]!=snapshot["headSnapshotId"]:
                        snapshot=self._exact_repair(key,root)
                    if not snapshot or snapshot["snapshotId"]!=snapshot["headSnapshotId"]: raise ValueError("missing or recovering snapshot")
                    if key=="legacy":
                        base=Path(self.env.get("XDG_DATA_HOME",Path.home()/".local/share"))/"neonocean"
                        scene=str(self.env.get("NEONOCEAN_LEGACY_SCENE_ROOT",base/"scenes"))
                        ecology=str(self.env.get("NEONOCEAN_LEGACY_ECOLOGY_ROOT",base/"ecology"))
                    else:
                        scene=str(root.parent/"scenes")
                        ecology=str(root.parent/"ecology")
                    roots={"world":str(root.resolve()),"scene":scene,"ecology":ecology,"ota":self.env["NEONOCEAN_OTA_ROOT"]}
                    self.locks[key]=handle
                    self.roots[key]=roots
                    self.opening[key]=snapshot["snapshotId"]
                    break
                except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):
                    if handle: handle.close()

    def publish(self,allow_admit=True):
        if not self.enabled: return
        state=self.worlds.read()
        mem=read_meminfo()
        allowed=(state["active"]==self.active and not state.get("pending")
                 and (state.get("last") or {}).get("state")!="activating")
        available=mem.get("MemAvailable",0)
        free=shutil.disk_usage(self.worlds.root).free
        if available<256*1024 or free<256*1024*1024:
            self.pressure=True
            self.recovery=0
        elif self.pressure and available>=512*1024 and free>=384*1024*1024:
            self.recovery+=1
            if self.recovery>=15:
                self.pressure=False
                self.recovery=0
        else:
            self.recovery=0
        pressure=self.pressure
        if allow_admit and allowed and not pressure and not self.roots and time.monotonic()>=self.next_admit:
            self.next_admit=time.monotonic()+5
            self._reserve()
            state=self.worlds.read()
            allowed=(state["active"]==self.active and not state.get("pending") and (state.get("last") or {}).get("state")!="activating")
        rows=[{"id":key,"roots":roots,"policy":state["worlds"].get(key,{}).get("backgroundPolicy","sleep") if allowed and key in state["worlds"] else "sleep"} for key,roots in self.roots.items()]
        atomic_json(self.runtime/"background-plan.json",{"version":1,"session":self.session,"active":self.active,"revision":state["revision"],"pressure":pressure,"diskSafe":free>=256*1024*1024,"rows":rows})

    def verify_closed(self):
        if not self.roots: return True
        try:
            path=self.runtime/"background-close.json"
            with path.open("rb") as stream: raw=stream.read(16385)
            if len(raw)>16384: return False
            receipt=json.loads(raw)
            if not valid_close(receipt,self.session,self.active,set(self.roots)): return False
            for row in receipt["rows"]:
                snap=self.worlds.snapshot(row["id"])
                if not snap or snap["snapshotId"]!=snap["headSnapshotId"] or snap["snapshotId"]<self.opening[row["id"]]: return False
                if row["state"]=="untouched" and snap["snapshotId"]!=self.opening[row["id"]]: return False
                # Engine savedAt is recorded after the subprocess returns; SQLite
                # savedAt is recorded before COMMIT. Do not compare these clocks.
                if row["state"]=="saved" and (snap["snapshotId"]<=self.opening[row["id"]] or snap["snapshotId"]!=row["snapshotId"]): return False
            return True
        except (OSError,ValueError,KeyError,TypeError,AttributeError,sqlite3.Error): return False

    def close(self):
        for handle in self.locks.values(): handle.close()
        self.locks.clear()

def valid_close(receipt,session,active,expected):
    if not isinstance(receipt,dict) or receipt.get("version")!=1 or receipt.get("session")!=session or receipt.get("active")!=active or receipt.get("ok") is not True: return False
    rows=receipt.get("rows")
    if not isinstance(rows,list) or len(rows)!=len(expected): return False
    ids=set()
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get("id"),str) or row["id"] in ids or row.get("state") not in ("saved","untouched"): return False
        ids.add(row["id"])
        if row["state"]=="saved" and (type(row.get("snapshotId")) is not int or row["snapshotId"]<=0 or type(row.get("completedTicks")) is not int or row["completedTicks"]<0 or type(row.get("savedAt")) not in (int,float) or not math.isfinite(row["savedAt"]) or row["savedAt"]<=0): return False
    return ids==expected

def locked_world(root):
    """An inactive world's engine lock is owned by a live context; reject archive."""
    root=Path(root)
    if not root.is_dir(): return False
    with (root/"engine.lock").open("a") as handle:
        try: fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return True
        return False

def effective_rows(runtime,session,active,revision,now=None):
    if not runtime or not session: return {}
    try:
        path=Path(runtime)/"background-health.json"
        age=(time.time() if now is None else now)-path.stat().st_mtime
        if not 0<=age<=8: return {}
        with path.open("rb") as stream: raw=stream.read(16385)
        if len(raw)>16384: return {}
        d=json.loads(raw)
        if d.get("version")!=1 or d.get("session")!=session or d.get("active")!=active or d.get("revision")!=revision: return {}
        rows=d.get("rows")
        if not isinstance(rows,list) or len(rows)>1: return {}
        valid={}
        for r in rows:
            if not isinstance(r,dict) or not isinstance(r.get("id"),str) or r["id"]==active or r.get("state") not in ("background","sleeping","limited","unavailable"): return {}
            if r.get("reason") not in (None,"","device_budget","ecology_fault","save_failed","snapshot_unavailable","status_stale","validation_required"): return {}
            valid[r["id"]]=r
        return valid
    except (OSError,ValueError,TypeError,AttributeError,KeyError): return {}
