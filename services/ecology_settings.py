"""Owner-controlled ecology policy. Stored outside world snapshots and OTA slots."""
import json
import struct
import time
from pathlib import Path
from .neonpack import atomic_json

STATUS=struct.Struct("<BBBBIBBBBHHHH")
DEFAULT={"revision":0,"activity":1,"breeding":1,"competition":1}
def valid(d):
    return (isinstance(d,dict) and set(d)==set(DEFAULT)
            and type(d["revision"]) is int and 0<=d["revision"]<=0xffffffff
            and all(type(d[k]) is int and 0<=d[k]<=2 for k in ("activity","breeding","competition")))
class EcologySettings:
    def __init__(self,root,runtime):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.path=self.root/"ecology.json"
        self.runtime=Path(runtime)
    def read(self):
        try:
            if self.path.stat().st_size<=2048:
                d=json.loads(self.path.read_text())
                if valid(d): return d
        except (OSError,ValueError): pass
        return DEFAULT.copy()
    def write(self,raw):
        if len(raw)!=9 or raw[:2]!=b"\x01\x01":
            raise ValueError("ecology command format")
        a,b,c=raw[2:5]
        revision=int.from_bytes(raw[5:9],"little")
        if max(a,b,c)>2 or revision!=self.read()["revision"] or revision==0xffffffff:
            raise ValueError("invalid ecology setting or stale revision")
        atomic_json(self.path,{"revision":revision+1,"activity":a,"breeding":b,"competition":c})
    def status(self):
        d=self.read()
        h={}
        try:
            p=self.runtime/"health.json"
            if p.stat().st_size<=8192 and time.time()-p.stat().st_mtime<8:
                value=json.loads(p.read_text())
                if isinstance(value,dict): h=value
        except (OSError,ValueError): pass
        mode={"view":0,"pet":1,"natural":2}.get(h.get("lifeMode"),255)
        enabled=int(bool(h.get("breedingEnabled")))|int(bool(h.get("territoryEnabled")))<<1
        applied=int(h.get("ecologyRevision")==d["revision"])
        def count(key): return max(0,min(65535,int(h.get(key,0))))
        return STATUS.pack(1,d["activity"],d["breeding"],d["competition"],d["revision"],
                           applied,mode,enabled,0,count("courtshipPairs"),count("broods"),count("births"),count("clashes"))
