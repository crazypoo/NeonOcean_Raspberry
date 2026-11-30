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
        self.bootstrap=None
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

    def read_combat(self):
        path=self.root/"combat.json"
        try:
            if path.stat().st_size<=1024:
                d=json.loads(path.read_text())
                if (isinstance(d,dict) and set(d)=={"revision","intensity"} and type(d["revision"]) is int and 0<=d["revision"]<=0xffffffff and type(d["intensity"]) is int and 0<=d["intensity"]<=3):
                    return d
        except (OSError,ValueError): pass
        return {"revision":0,"intensity":2}
    def write_combat(self,raw):
        if len(raw)!=7 or raw[:2]!=b"\x01\x01" or raw[2]>3:
            raise ValueError("combat command format")
        rev=int.from_bytes(raw[3:7],"little")
        if rev!=self.read_combat()["revision"] or rev==0xffffffff:
            raise ValueError("stale combat revision")
        atomic_json(self.root/"combat.json",{"revision":rev+1,"intensity":raw[2]})
    def combat_status(self):
        d=self.read_combat()
        h={}
        try:
            p=self.runtime/"health.json"
            if p.stat().st_size<=8192 and time.time()-p.stat().st_mtime<8:
                value=json.loads(p.read_text())
                if isinstance(value,dict): h=value
        except (OSError,ValueError): pass
        def count(k): return max(0,min(65535,int(h.get(k,0))))
        return struct.pack("<BBIBBBHHH",1,d["intensity"],d["revision"],int(h.get("combatRevision")==d["revision"] and h.get("combatIntensity")==d["intensity"]),int(bool(h.get("combatEnabled"))),int(bool(h)),count("combatStrikes"),count("combatDefenses"),count("combatInterventions"))

    def bootstrap_default(self,key,field,fallback):
        if self.bootstrap is None:
            return fallback
        record=self.bootstrap.committed_config()
        if not record:
            return fallback
        value=record["config"][field]
        if field=="mode": value=("view","pet","natural").index(value)
        return {"revision":record[key], "mode" if field=="mode" else "scale":value}
    def read_mode(self):
        default=self.bootstrap_default("modeRevision","mode",{"revision":0,"mode":255})
        path=self.root/"mode.json"
        try:
            if path.stat().st_size<=1024:
                d=json.loads(path.read_text())
                if (isinstance(d,dict) and set(d)=={"revision","mode"} and type(d["revision"]) is int and 0<=d["revision"]<=0xffffffff and type(d["mode"]) is int and d["mode"] in (0,1,2)):
                    return d if d["revision"]>default["revision"] or default["mode"]==255 else default
        except (OSError,ValueError): pass
        return default
    def write_mode(self,raw):
        if self.bootstrap is not None and self.bootstrap.status()["state"]!="running":
            raise ValueError("initialize world first")
        if len(raw)!=7 or raw[:2]!=b"\x01\x01" or raw[2]>2:
            raise ValueError("mode command format")
        rev=int.from_bytes(raw[3:7],"little")
        if rev!=self.read_mode()["revision"] or rev==0xffffffff:
            raise ValueError("stale mode revision")
        atomic_json(self.root/"mode.json",{"revision":rev+1,"mode":raw[2]})
    def mode_status(self):
        d=self.read_mode()
        h={}
        try:
            p=self.runtime/"health.json"
            if p.stat().st_size<=8192 and time.time()-p.stat().st_mtime<8:
                value=json.loads(p.read_text())
                if isinstance(value,dict): h=value
        except (OSError,ValueError): pass
        actual={"view":0,"pet":1,"natural":2}.get(h.get("lifeMode"),255)
        applied=int(actual!=255 and h.get("modeRevision")==d["revision"] and (d["mode"]==255 or actual==d["mode"]))
        return struct.pack("<BBIBBB",1,d["mode"],d["revision"],applied,actual,int(actual!=255))

    def read_balance(self):
        import os
        path=self.root/"balance-policy.json"
        try:
            if path.stat().st_size<=1024:
                d=json.loads(path.read_text())
                if (isinstance(d,dict) and set(d)=={"revision","flags"} and type(d["revision"]) is int and 0<=d["revision"]<=0xffffffff and type(d["flags"]) is int and 0<=d["flags"]<=31 and (d["flags"]&17)!=17):
                    return d
        except (OSError,ValueError): pass
        return {"revision":0,"flags":int(os.getenv("NEONOCEAN_ALLOW_EXTINCTION")!="1") | (2 if os.getenv("NEONOCEAN_DISEASE")=="1" else 0) | 4}
    def write_balance(self,raw):
        if len(raw)!=7 or raw[:2]!=b"\x01\x01" or raw[2]>31 or (raw[2]&17)==17:
            raise ValueError("balance policy format")
        rev=int.from_bytes(raw[3:7],"little")
        if rev!=self.read_balance()["revision"] or rev==0xffffffff:
            raise ValueError("stale balance revision")
        atomic_json(self.root/"balance-policy.json",{"revision":rev+1,"flags":raw[2]})
    def balance_status(self):
        d=self.read_balance()
        h={}
        try:
            p=self.runtime/"health.json"
            if p.stat().st_size<=8192 and time.time()-p.stat().st_mtime<8:
                value=json.loads(p.read_text())
                if isinstance(value,dict): h=value
        except (OSError,ValueError): pass
        actual=h.get("balanceFlags",255)
        if type(actual) is not int or not 0<=actual<=31 or (actual&17)==17:
            actual=255
        applied=int(actual==d["flags"] and h.get("balancePolicyRevision")==d["revision"])
        return struct.pack("<BBIBBB",1,d["flags"],d["revision"],applied,actual,int(actual!=255))

    def read_lifetime(self):
        default=self.bootstrap_default("lifetimeRevision","timeScale",{"revision":0,"scale":1})
        path=self.root/"lifetime.json"
        try:
            if path.stat().st_size<=1024:
                d=json.loads(path.read_text())
                if (isinstance(d,dict) and set(d)=={"revision","scale"} and type(d["revision"]) is int and 0<=d["revision"]<=0xffffffff and type(d["scale"]) is int and 1<=d["scale"]<=365):
                    return d if d["revision"]>default["revision"] else default
        except (OSError,ValueError): pass
        return default
    def write_lifetime(self,raw):
        if self.bootstrap is not None and self.bootstrap.status()["state"]!="running":
            raise ValueError("initialize world first")
        if len(raw)!=8 or raw[:2]!=b"\x01\x01":
            raise ValueError("lifetime command format")
        scale,rev=struct.unpack_from("<HI",raw,2)
        if not 1<=scale<=365 or rev!=self.read_lifetime()["revision"] or rev==0xffffffff:
            raise ValueError("invalid lifetime scale or stale revision")
        atomic_json(self.root/"lifetime.json",{"revision":rev+1,"scale":scale})
    def lifetime_status(self):
        d=self.read_lifetime()
        h={}
        try:
            p=self.runtime/"health.json"
            if p.stat().st_size<=8192 and 0<=time.time()-p.stat().st_mtime<8:
                value=json.loads(p.read_text())
                if isinstance(value,dict): h=value
        except (OSError,ValueError): pass
        actual=h.get("lifeTimeScale",0)
        if type(actual) not in (int,float) or not 1<=actual<=365 or actual!=int(actual):
            actual=0
        actual=int(actual)
        applied=int(actual==d["scale"] and h.get("lifetimeRevision")==d["revision"])
        return struct.pack("<BHIBHB",1,d["scale"],d["revision"],applied,actual,int(actual!=0))
