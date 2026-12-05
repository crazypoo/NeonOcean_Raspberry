"""Persist owner-selected render settings independently of world and release slots."""
import json
import math
import struct
import time
from pathlib import Path
from .neonpack import atomic_json

SCALES=(0.375,0.5,0.75,1.0)
QUALITY=("auto","low","balanced","high")
STATUS=struct.Struct("<BBBBIBBBBBhHB")
# version, requested quality, flags, resolution, revision, applied quality,
# applied flags, applied scale in eighths, thermal level, applied revision match,
# temperature tenths C (-32768 unknown), fps tenths, reserved
def defaults(env):
    quality=env.get("NEONOCEAN_QUALITY","auto")
    try: scale=float(env.get("NEONOCEAN_INTERNAL_SCALE","0.5" if env.get("NEONOCEAN_PI_PROFILE")=="1" else "1"))
    except ValueError: scale=0.5
    if not math.isfinite(scale): scale=0.5
    return {"revision":0,"quality":QUALITY.index(quality) if quality in QUALITY else 0,
            # The renderer treats these implemented controls as default-on;
            # keep persisted settings and status probes consistent for direct
            # launches where the supervisor has not materialized the env.
            "atlas":env.get("NEONOCEAN_ATLAS","1")!="0","dynamic":env.get("NEONOCEAN_DYNAMIC_SCALE","1")!="0",
            "resolution":min(range(4),key=lambda i:abs(SCALES[i]-scale))}
def valid(d):
    return (isinstance(d,dict) and set(d)=={"revision","quality","atlas","dynamic","resolution"}
            and type(d["revision"]) is int and 0<=d["revision"]<=0xffffffff
            and type(d["quality"]) is int and d["quality"] in range(4)
            and type(d["resolution"]) is int and d["resolution"] in range(4)
            and type(d["atlas"]) is bool and type(d["dynamic"]) is bool)
class Graphics:
    def __init__(self,root,runtime,env):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.path=self.root/"graphics.json"
        self.runtime=Path(runtime)
        self.default=defaults(env)
        from .display_settings import DisplaySettings
        self.presentation=DisplaySettings(root,runtime)
        from .render_ceiling import RenderCeiling
        self.ceiling=RenderCeiling(root,runtime)
    def read(self):
        try:
            if self.path.stat().st_size<=2048:
                d=json.loads(self.path.read_text())
                if valid(d): return d
        except (OSError,ValueError): pass
        return self.default.copy()
    def write(self,raw):
        if len(raw)!=9 or raw[:2]!=b"\x01\x01":
            raise ValueError("graphics command format")
        q,flags,res=raw[2:5]
        rev=int.from_bytes(raw[5:9],"little")
        d=self.read()
        if q>3 or flags>3 or res>3 or rev!=d["revision"] or rev==0xffffffff:
            raise ValueError("invalid graphics setting or stale revision")
        d={"revision":rev+1,"quality":q,"atlas":bool(flags&1),"dynamic":bool(flags&2),"resolution":res}
        atomic_json(self.path,d)
    def status(self):
        d=self.read()
        h={}
        try:
            p=self.runtime/"health.json"
            if p.stat().st_size<=8192 and time.time()-p.stat().st_mtime<8:
                h=json.loads(p.read_text())
                if not isinstance(h,dict): h={}
        except (OSError,ValueError): pass
        q=h.get("quality","")
        scale=h.get("internalScale")
        applied=1 if h.get("graphicsRevision")==d["revision"] else 0
        return STATUS.pack(1,d["quality"],int(d["atlas"])|int(d["dynamic"])<<1,d["resolution"],d["revision"],
          QUALITY.index(q) if q in QUALITY else 255,int(bool(h.get("atlasEnabled")))|int(bool(h.get("dynamicScale")))<<1,
          max(3,min(8,round(scale*8))) if isinstance(scale,(float,int)) and math.isfinite(scale) and abs(scale*8-round(scale*8))<1e-6 else 255,
          int(h.get("thermalLevel",0)),applied,int(h.get("temperatureTenths",-32768)),max(0,min(65535,round(float(h.get("fps",0))*10))),0)
