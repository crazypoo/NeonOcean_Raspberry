"""Independent bounded custom render ceiling; V1 preset and thermal limits win."""
import fcntl
import json
import struct
import time
from pathlib import Path
from .neonpack import atomic_json

FRAME=struct.Struct("<BBHI")
STATUS=struct.Struct("<BHIHB")

def valid_width(width):
    return type(width) is int and (width==0 or 480<=width<=1280 and width%32==0)

class RenderCeiling:
    def __init__(self,root,runtime):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.path=self.root/"render-ceiling.json"
        self.runtime=Path(runtime)

    def read(self):
        try:
            with self.path.open("rb") as stream: raw=stream.read(1025)
            if len(raw)<=1024:
                d=json.loads(raw)
                if isinstance(d,dict) and set(d)=={"revision","width"} and type(d["revision"]) is int and 0<=d["revision"]<=0xffffffff and valid_width(d["width"]): return d
        except (OSError,ValueError,TypeError): pass
        return {"revision":0,"width":0}

    def write(self,raw):
        if len(raw)!=FRAME.size: raise ValueError("ceiling frame length")
        version,op,width,rev=FRAME.unpack(raw)
        if version!=2 or op!=1 or not valid_width(width): raise ValueError("ceiling frame")
        with (self.root/"render-ceiling.lock").open("a") as handle:
            fcntl.flock(handle,fcntl.LOCK_EX)
            d=self.read()
            if rev!=d["revision"] or rev==0xffffffff: raise ValueError("ceiling revision")
            if width!=d["width"]: atomic_json(self.path,{"revision":rev+1,"width":width})

    def status(self):
        d=self.read()
        actual=0
        applied=False
        try:
            p=self.runtime/"health.json"
            if 0<=time.time()-p.stat().st_mtime<8:
                with p.open("rb") as stream: raw=stream.read(65537)
                if len(raw)<=65536:
                    h=json.loads(raw).get("renderCeilingV2",{})
                    if isinstance(h,dict) and h.get("applied") is True and h.get("revision")==d["revision"] and h.get("width")==d["width"] and valid_width(h.get("actualWidth")) and h["actualWidth"]>0 and (d["width"]==0 or h["actualWidth"]<=d["width"]):
                        actual=h["actualWidth"]
                        applied=True
        except (OSError,ValueError,TypeError,AttributeError): pass
        return STATUS.pack(2,d["width"],d["revision"],actual,int(applied))
