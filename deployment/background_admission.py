"""Opt-in developer runtime admission. Never changes the release capacity gate."""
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
from services.neonpack import atomic_json

def background_enabled(env):
    return (env.get("NEONOCEAN_BACKGROUND_EXPERIMENT")=="1"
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
        self.env.pop("NEONOCEAN_BACKGROUND_SESSION",None)
        self.enabled=worlds is not None and background_enabled(env)
        self.pressure=False
        self.recovery=0

    def acquire(self):
        if not self.enabled: return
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
                    if not self.worlds.snapshot(key): raise ValueError("missing snapshot")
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
                    break
                except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):
                    if handle: handle.close()
        if self.roots:
            self.env["NEONOCEAN_BACKGROUND_SESSION"]=self.session
            self.publish()

    def publish(self):
        if not self.roots: return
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
        rows=[{"id":key,"roots":roots,"policy":state["worlds"].get(key,{}).get("backgroundPolicy","sleep") if allowed and key in state["worlds"] else "sleep"} for key,roots in self.roots.items()]
        atomic_json(self.runtime/"background-plan.json",{"version":1,"session":self.session,"active":self.active,"revision":state["revision"],"pressure":pressure,"rows":rows})

    def close(self):
        for handle in self.locks.values(): handle.close()
        self.locks.clear()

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
        return {r["id"]:r for r in rows if isinstance(r,dict) and isinstance(r.get("id"),str) and r.get("state") in ("background","sleeping","limited","unavailable")}
    except (OSError,ValueError,TypeError,AttributeError,KeyError): return {}
