"""Revisioned presentation-only settings. Never writes compositor or world state."""
import fcntl
import json
import struct
import time
from contextlib import contextmanager
from pathlib import Path
from .neonpack import atomic_json

STATUS = struct.Struct("<BBBBIBB")
DEFAULT = {"revision":0,"aspect":0,"orientation":0,"pending":False,"previous":[0,0],"deadline":0}

class DisplaySettings:
    def __init__(self, root, runtime, clock=time.time):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.path=self.root/"presentation.json"
        self.runtime=Path(runtime)
        self.clock=clock

    @contextmanager
    def lock(self):
        with (self.root/"presentation.lock").open("a") as handle:
            fcntl.flock(handle,fcntl.LOCK_EX)
            yield

    def read(self):
        try:
            with self.path.open("rb") as stream:
                raw=stream.read(2049)
            if len(raw)>2048:
                return DEFAULT.copy()
            d=json.loads(raw)
            if (set(d)==set(DEFAULT) and type(d["revision"]) is int and 0<=d["revision"]<=0xffffffff
                and type(d["aspect"]) is int and d["aspect"] in (0,1)
                and type(d["orientation"]) is int and d["orientation"] in (0,1,2)
                and type(d["pending"]) is bool and isinstance(d["previous"],list) and len(d["previous"])==2
                and type(d["previous"][0]) is int and d["previous"][0] in (0,1)
                and type(d["previous"][1]) is int and d["previous"][1] in (0,1,2)
                and type(d["deadline"]) is int and 0<=d["deadline"]<=0x1fffffffffffff):
                return d
        except (OSError,ValueError,TypeError,KeyError): pass
        return DEFAULT.copy()

    def effective(self):
        try:
            p=self.runtime/"health.json"
            if not 0<=self.clock()-p.stat().st_mtime<8: return {}
            with p.open("rb") as stream:
                raw=stream.read(65537)
            if len(raw)>65536: return {}
            h=json.loads(raw)
            v=h.get("displayV2")
            if isinstance(v,dict) and v.get("version")==2 and type(v.get("revision")) is int and 0<=v["revision"]<=0xffffffff and type(v.get("aspect")) is int and v["aspect"] in (0,1) and type(v.get("orientation")) is int and v["orientation"] in (0,1,2):
                return v
        except (OSError,ValueError,TypeError,AttributeError): pass
        return {}

    def settle(self):
        with self.lock():
            d=self.read()
            if not d["pending"]: return d
            h=self.effective()
            if self.clock()>=d["deadline"] or self.clock()<d["deadline"]-21:
                d.update(revision=d["revision"]+1,aspect=d["previous"][0],orientation=d["previous"][1],pending=False,deadline=0)
            elif h.get("revision")==d["revision"] and h.get("aspect")==d["aspect"] and h.get("orientation")==d["orientation"]:
                d.update(pending=False,deadline=0,previous=[d["aspect"],d["orientation"]])
            else: return d
            atomic_json(self.path,d)
            return d

    def write(self, raw):
        if len(raw)!=8 or raw[:2]!=b"\x02\x01" or raw[2] not in (0,1) or raw[3] not in (0,1,2):
            raise ValueError("display settings frame")
        with self.lock():
            d=self.read()
            revision=int.from_bytes(raw[4:],"little")
            if d["pending"] or revision!=d["revision"] or revision>=0xfffffffe:
                raise ValueError("display settings busy or stale revision")
            if [raw[2],raw[3]]==[d["aspect"],d["orientation"]]: return
            atomic_json(self.path,{"revision":revision+1,"aspect":raw[2],"orientation":raw[3],
                "pending":True,"previous":[d["aspect"],d["orientation"]],"deadline":int(self.clock())+20})

    def status(self):
        d=self.settle()
        h=self.effective()
        applied=h.get("revision")==d["revision"] and h.get("aspect")==d["aspect"] and h.get("orientation")==d["orientation"]
        return STATUS.pack(2,d["aspect"],d["orientation"],int(d["pending"])|int(applied)<<1,d["revision"],h.get("aspect",255),h.get("orientation",255))
