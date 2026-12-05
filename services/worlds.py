"""Multi-world V1: a durable manifest and isolated SQLite/scene/ecology roots.
Only the supervisor activates requests, after a successful renderer flush.
"""
import fcntl
import os
import shutil
import sqlite3
import time
from pathlib import Path
from contextlib import contextmanager
from copy import deepcopy
from .neonpack import atomic_json, strict_json
from .world_store import WorldStore
from .bootstrap import config_valid, token, valid_request_id, STARTERS

LIMIT=8
ARCHIVE_LIMIT=24
MANIFEST="worlds-v1.json"

class Worlds:
    def __init__(self,root):
        self.root=Path(root)
        self.path=self.root/MANIFEST
    @contextmanager
    def locked(self):
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        with (self.root/"worlds.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            yield
    def read(self):
        if not self.path.exists():
            return {"schemaVersion":1,"revision":0,"active":"legacy","worlds":{"legacy":{"id":"legacy","config":None}},"pending":None,"last":None}
        if self.path.stat().st_size>32768:
            raise ValueError("world manifest size")
        d=strict_json(self.path.read_bytes())
        if d.get("schemaVersion")!=1 or type(d.get("revision")) is not int or not 0<=d["revision"]<2147483647 or not isinstance(d.get("worlds"),dict) or not 1<=len(d["worlds"])<=LIMIT or d.get("active") not in d["worlds"] or "legacy" not in d["worlds"]:
            raise ValueError("world manifest")
        epoch=d.get("activationEpoch",d["revision"])
        if type(epoch) is not int or not d["revision"]<=epoch<2147483647: raise ValueError("world activation epoch")
        if d.get("pending") is not None and not isinstance(d["pending"],dict): raise ValueError("pending world transition")
        if d.get("last") is not None and (not isinstance(d["last"],dict) or d["last"].get("state") not in ("activating","completed","failed")): raise ValueError("last world transition")
        archived=d.get("archived",{})
        if not isinstance(archived,dict) or len(archived)>ARCHIVE_LIMIT or "legacy" in archived or set(archived)&set(d["worlds"]): raise ValueError("world archive")
        for key,row in {**d["worlds"],**archived}.items():
            if not isinstance(row,dict): raise ValueError("world row")
            if key!="legacy" and not valid_request_id(key):
                raise ValueError("world id")
            if row.get("id")!=key:
                raise ValueError("world row")
            if key!="legacy": config_valid(row["config"])
            if "name" in row: self.validate_name(row["name"])
            if "backgroundPolicy" in row and row["backgroundPolicy"] not in ("continue","sleep"): raise ValueError("background policy")
        return d
    @staticmethod
    def validate_name(value):
        if not isinstance(value,str) or not 1<=len(value)<=40 or value!=value.strip() or any(ord(ch)<32 or ord(ch)==127 for ch in value):
            raise ValueError("world name")
        return value
    def transitioning(self):
        d=self.read()
        return bool(d["pending"] or (d["last"] and d["last"]["state"]=="activating"))

    def context(self):
        # Manifest revision is an activation fence, not a population revision.
        d=self.read()
        return {"worldId":d["active"],"worldEpoch":d.get("activationEpoch",d["revision"])}

    def require_context(self,cmd,session_world=None):
        d=self.read()
        if d["pending"] or (d["last"] and d["last"]["state"]=="activating"):
            raise ValueError("world transition pending")
        if session_world is not None and session_world!=d["active"]:
            raise ValueError("world session changed")
        if cmd.get("worldId")!=d["active"] or type(cmd.get("worldEpoch")) is not int or cmd["worldEpoch"]!=d.get("activationEpoch",d["revision"]):
            raise ValueError("world context changed")

    def renew_activation(self):
        # Each process activation gets a fresh persisted fence. Do not change
        # manifest CAS revision: the stable OTA trial journal pins that revision.
        with self.locked():
            d=self.read()
            # Do not invalidate a staged transaction's maintenance epoch
            # merely because the supervisor attempted a restart.
            from .shared_world_fence import require_activation_ready
            require_activation_ready(self.world_root(d["active"]))
            epoch=d.get("activationEpoch",d["revision"])
            if epoch>=2147483646: raise ValueError("world activation epoch exhausted")
            d["activationEpoch"]=epoch+1
            atomic_json(self.path,d)
            return self.context()

    def commit(self,d):
        # All manifest writes advance the activation epoch, including
        # unrelated name/policy edits. Preserve a pending authority scope.
        from .shared_world_fence import require_activation_ready
        require_activation_ready(self.world_root(self.read()["active"]))
        epoch=d.get("activationEpoch",d["revision"])
        if d["revision"]>=2147483646 or epoch>=2147483646: raise ValueError("world revision exhausted")
        d["revision"]+=1
        d["activationEpoch"]=epoch+1
        atomic_json(self.path,d)
    def world_root(self,key):
        if key=="legacy": return self.root
        if not valid_request_id(key): raise ValueError("world id")
        return self.root/"instances"/key/"world"
    def snapshot(self,key):
        root=self.world_root(key)
        if not (root/"world.sqlite3").exists(): return {}
        store=WorldStore(root,readonly=True)
        try: return store.load()
        finally: store.close()
    def durable_head(self,key):
        from .shared_world_fence import require_startable
        require_startable(self.world_root(key))
        snap=self.snapshot(key)
        return bool(snap and snap.get("snapshotId")==snap.get("headSnapshotId"))
    def summary(self):
        d=self.read()
        rows=[]
        for key,row in d["worlds"].items():
            try:
                snap=self.snapshot(key)
                if key!=d["active"] and snap and snap.get("snapshotId")!=snap.get("headSnapshotId"):
                    raise ValueError("inactive world head invalid")
                cfg=snap.get("data",{}).get("bootstrap",{}).get("config") or row.get("config")
                life=snap.get("data",{}).get("life",{})
                rows.append({"id":key,"config":cfg,"population":len(snap["data"]["world"]["creatures"]) if snap else 0,"savedAt":snap.get("savedAt"),"mode":life.get("mode"),"timeScale":life.get("time_scale"),"state":"active" if key==d["active"] and snap else "paused" if snap else "creating"})
            except (OSError,sqlite3.Error,ValueError,KeyError,TypeError):
                rows.append({"id":key,"config":row.get("config"),"population":0,"state":"error"})
        from deployment.background_admission import effective_rows, locked_world as locked_context
        effective=effective_rows(os.getenv("NEONOCEAN_RUNTIME_DIR"),os.getenv("NEONOCEAN_BACKGROUND_SESSION"),d["active"],d["revision"])
        for row in rows:
            policy=d["worlds"][row["id"]].get("backgroundPolicy","sleep")
            row["backgroundV1"]={"version":1,"policy":policy,"state":"foreground" if row["state"]=="active" else "unavailable" if row["state"]=="error" else "creating" if row["state"]=="creating" else "sleeping" if policy=="sleep" else "limited","reason":"validation_required" if row["state"]=="paused" and policy=="continue" else None}
            live=effective.get(row["id"],{})
            if row["state"]=="paused" and not live and os.getenv("NEONOCEAN_BACKGROUND_SESSION"):
                if locked_context(self.world_root(row["id"])):
                    row["backgroundV1"].update(state="limited",reason="status_stale")
                elif policy=="continue":
                    row["backgroundV1"].update(state="limited",reason="device_budget")
            if row["state"]=="paused" and live:
                state=live["state"]
                if policy=="sleep" and state not in ("sleeping","unavailable"): state="limited"
                row["backgroundV1"].update(state=state,reason=live.get("reason") or ("device_budget" if state=="limited" else None))
                if state=="limited" and live.get("retiring") is True:
                    row["backgroundV1"]["retiring"]=True
                for field in ("population","snapshotId"):
                    n=live.get(field)
                    if type(n) is int and 0<=n<2**53:
                        row["backgroundV1"]["livePopulation" if field=="population" else "snapshotId"]=n
                for field in ("completedTicks","debtSeconds","pausedSeconds","cpuUs","lifeClock","elapsed","saveErrors"):
                    import math
                    n=live.get(field)
                    if type(n) in (int,float) and math.isfinite(n) and n>=0: row["backgroundV1"][field]=n
            if "name" in d["worlds"][row["id"]]: row["name"]=d["worlds"][row["id"]]["name"]
        archived=[{"id":key,"config":row["config"],"name":row.get("name"),"population":0,"state":"archived"} for key,row in d.get("archived",{}).items()]
        from .world_observation import read_observation
        result={"schemaVersion":1,"revision":d["revision"],"activationEpoch":d.get("activationEpoch",d["revision"]),"activeWorldId":d["active"],"worlds":rows,"pending":d["pending"],"last":d["last"],"limit":LIMIT,"archivedWorlds":archived,"archiveLimit":ARCHIVE_LIMIT,"lastMaintenance":d.get("lastMaintenance")}
        from .universe import Universe
        result["universeV1"]=Universe(self).projection(d)
        observation=read_observation(d)
        latest=self.read()
        if observation and latest["revision"]==d["revision"] and latest.get("activationEpoch",latest["revision"])==result["activationEpoch"] and latest["active"]==d["active"]:
            result["observationV1"]=observation
        return result
    def command(self,cmd):
        from . import scale_founders
        op=cmd.get("op")
        if op=="world_list" and set(cmd)=={"op"}: return self.summary()
        if op in ("universe_initialize","universe_retry"):
            from .universe import Universe
            return Universe(self).command(cmd)
        if op=="world_preview" and set(cmd)=={"op","config"}:
            b=config_valid(cmd["config"])
            d=self.read()
            return {"schemaVersion":1,"revision":d["revision"],"config":cmd["config"],"previewToken":token(cmd["config"]),"population":b["seedPopulation"],"count":b["seedCapacity"],"ready":b["id"] in STARTERS and b.get("runtime",{}).get("ready") is True and b["seedCapacity"]>0 and len(d["worlds"])<LIMIT and not d["pending"] and not (d["last"] and d["last"]["state"]=="activating"),**scale_founders.preview_fields(b)}
        if op in ("world_rename","world_archive","world_restore","world_background"):
            return self.maintain(cmd)
        if op not in ("world_create","world_switch"): raise ValueError("world operation")
        expected={"op","requestId","revision","config","previewToken"} if op=="world_create" else {"op","requestId","revision","worldId"}
        if set(cmd)!=expected or not valid_request_id(cmd["requestId"]) or type(cmd["revision"]) is not int: raise ValueError("world command")
        with self.locked():
            release=os.environ.get("NEONOCEAN_RELEASE_ROOT")
            if release and (Path(release)/"trial.json").exists():
                raise ValueError("software trial in progress")
            d=self.read()
            retry_failed=False
            if d["pending"] or d["last"]:
                previous=d["pending"] or d["last"].get("command")
                if previous and previous.get("requestId")==cmd["requestId"]:
                    if previous!=cmd: raise ValueError("request conflict")
                    if d["pending"] or d["last"]["state"]!="failed":
                        return self.summary()
                    retry_failed=True
                if d["pending"]: raise ValueError("world transition busy")
            if d.get("last") and d["last"]["state"]=="activating": raise ValueError("world activation pending")
            if cmd["revision"]!=d["revision"] or not self.durable_head(d["active"]): raise ValueError("world revision or initial setup")
            if op=="world_create":
                b=config_valid(cmd["config"])
                existing=d["worlds"].get(cmd["requestId"])
                retry_target=(retry_failed and existing is not None and existing.get("config")==cmd["config"] and not self.snapshot(cmd["requestId"]))
                at_capacity=len(d["worlds"])>=LIMIT and existing is None
                if b["id"] not in STARTERS or b.get("runtime",{}).get("ready") is not True or b["seedCapacity"]<=0 or cmd["previewToken"]!=token(cmd["config"]) or at_capacity or (existing is not None and not retry_target) or cmd["requestId"] in d.get("archived",{}):
                    raise ValueError("world create blocked")
                if shutil.disk_usage(self.root).free<128*1024*1024: raise ValueError("world disk capacity")
            elif not isinstance(cmd["worldId"],str) or cmd["worldId"] not in d["worlds"] or cmd["worldId"]==d["active"] or not self.durable_head(cmd["worldId"]):
                raise ValueError("world switch blocked")
            d["pending"]=deepcopy(cmd)
            self.commit(d)
        return self.summary()
    def maintain(self,cmd):
        op=cmd["op"]
        expected={"op","requestId","revision","worldId"}|({"name"} if op=="world_rename" else {"policy"} if op=="world_background" else set())
        if set(cmd)!=expected or not valid_request_id(cmd["requestId"]) or type(cmd["revision"]) is not int:
            raise ValueError("world maintenance command")
        key=cmd["worldId"]
        if not isinstance(key,str) or (key!="legacy" and not valid_request_id(key)):
            raise ValueError("world ID")
        with self.locked():
            release=os.environ.get("NEONOCEAN_RELEASE_ROOT")
            if release and (Path(release)/"trial.json").exists(): raise ValueError("software trial in progress")
            d=self.read()
            previous=d.get("lastMaintenance")
            if previous and previous["requestId"]==cmd["requestId"]:
                if previous!=cmd: raise ValueError("request conflict")
                return self.summary()
            if d["pending"] or (d["last"] and d["last"]["state"]=="activating") or d["revision"]!=cmd["revision"]:
                raise ValueError("world transition or revision")
            archived=d.setdefault("archived",{})
            if op=="world_rename":
                row=d["worlds"].get(key) or archived.get(key)
                if row is None: raise ValueError("unknown world")
                row["name"]=self.validate_name(cmd["name"])
            elif op=="world_background":
                if key==d["active"] or key not in d["worlds"] or cmd["policy"] not in ("continue","sleep") or not self.snapshot(key):
                    raise ValueError("background policy unavailable")
                d["worlds"][key]["backgroundPolicy"]=cmd["policy"]
            elif op=="world_archive":
                if key in ("legacy",d["active"]) or key not in d["worlds"] or len(archived)>=ARCHIVE_LIMIT:
                    raise ValueError("world archive blocked")
                from .universe import Universe
                if key in Universe(self).protected_world_ids():
                    raise ValueError("canonical ocean world is protected")
                from deployment.background_admission import locked_world
                if locked_world(self.world_root(key)): raise ValueError("world context still owned; stop experimental session first")
                # Only change manifest membership. No recursive deletion, no DB mutation.
                row=d["worlds"].pop(key)
                if not self.snapshot(key): row["archiveIncomplete"]=True
                archived[key]=row
            elif op=="world_restore":
                if key not in archived or len(d["worlds"])>=LIMIT or not self.snapshot(key):
                    raise ValueError("world restore blocked")
                d["worlds"][key]=archived.pop(key)
                d["worlds"][key].pop("archiveIncomplete",None)
            else: raise ValueError("world maintenance operation")
            d["lastMaintenance"]=deepcopy(cmd)
            self.commit(d)
        return self.summary()

    def activate(self,expected_active):
        """Called only after old engine exits with save-ok, under supervisor lock."""
        with self.locked():
            d=self.read(); cmd=d["pending"]
            if not cmd or d["active"]!=expected_active: raise ValueError("world transition changed")
            if not self.durable_head(expected_active): raise ValueError("source head not durable")
            if cmd["op"]=="world_create":
                key=cmd["requestId"]
                root=self.world_root(key)
                root.mkdir(parents=True,exist_ok=True,mode=0o700)
                if self.snapshot(key): raise ValueError("unexpected existing world")
                record={"schemaVersion":1,"requestId":key,"config":cmd["config"],"modeRevision":0,"lifetimeRevision":0}
                request=root/"bootstrap-request.json"
                if request.exists():
                    existing=strict_json(request.read_bytes())
                    if existing.get("requestId")!=key or existing.get("config")!=cmd["config"]:
                        raise ValueError("world bootstrap retry conflict")
                else:
                    atomic_json(request,record)
                if key in d["worlds"]:
                    if d["worlds"][key].get("config")!=cmd["config"]:
                        raise ValueError("world retry config changed")
                else:
                    d["worlds"][key]={"id":key,"config":cmd["config"],"backgroundPolicy":"continue"}
            else:
                key=cmd["worldId"]
                if not self.durable_head(key): raise ValueError("destination head unavailable")
            d["active"]=key
            d["pending"]=None
            d["last"]={"command":cmd,"from":expected_active,"to":key,"state":"activating"}
            self.commit(d)
            return key
    def activate_live(self,source,command,revision,heads):
        """Both live owners are frozen, both engine locks held by supervisor."""
        with self.locked():
            d=self.read()
            target=command.get("worldId")
            if command.get("op")!="world_switch" or d["pending"]!=command or d["revision"]!=revision or d["active"]!=source or source==target or target not in d["worlds"] or set(heads)!={source,target}:
                raise ValueError("live transition changed")
            for key,head in heads.items():
                from .shared_world_fence import require_startable
                require_startable(self.world_root(key))
                snap=self.snapshot(key)
                if type(head) is not int or head<=0 or not snap or snap["snapshotId"]!=head or snap["headSnapshotId"]!=head:
                    raise ValueError("live transition head changed")
            d["active"]=target
            d["pending"]=None
            d["last"]={"command":deepcopy(command),"from":source,"to":target,"state":"activating"}
            self.commit(d)
            return self.read()

    def finish(self,key,success):
        with self.locked():
            d=self.read(); last=d["last"]
            if not last or last["state"]!="activating" or last["to"]!=key or d["active"]!=key: return
            if success:
                if not self.durable_head(key): raise ValueError("destination head not durable")
                last["state"]="completed"
            else:
                # Retain target files and registry row, even on failure. No deletion.
                if not self.durable_head(last["from"]): raise ValueError("rollback source head unavailable")
                d["active"]=last["from"]
                last["state"]="failed"
            self.commit(d)
    def fail_pending(self,key):
        with self.locked():
            d=self.read()
            if d["active"]==key and d["pending"]:
                d["last"]={"command":d["pending"],"from":key,"to":None,"state":"failed"}
                d["pending"]=None
                self.commit(d)
