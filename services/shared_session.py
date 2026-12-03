"""Read-only compatibility and peer lifecycle. No world or resource writes."""
import re
import time
import secrets
from . import shared_contract as w

BIOMES={
    "pacific":("pacific_reef","pacific_kelp","pacific_deep"),
    "atlantic":("atlantic_reef","atlantic_shelf","atlantic_deep"),
    "indian":("indian_reef","indian_seagrass","indian_deep"),
    "arctic":("arctic_ice","arctic_shelf","arctic_deep"),
    "southern":("southern_ice","southern_shelf","southern_open"),
}
FIELDS={"ocean","biome","engine","ledger","resourceDigest","mode","clockRatio"}

def descriptor(value):
    if not isinstance(value,dict) or set(value)!=FIELDS: raise ValueError("shared compatibility descriptor")
    ocean=value["ocean"];biome=value["biome"]
    if not isinstance(ocean,str) or ocean not in BIOMES or biome not in BIOMES[ocean]: raise ValueError("shared ocean/biome")
    for field in ("engine","ledger"):
        if not isinstance(value[field],str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,40}",value[field]): raise ValueError("shared model version")
    if not w.hex64(value["resourceDigest"]) or value["mode"] not in ("view","pet","natural"):
        raise ValueError("shared resources or life mode")
    ratio=value["clockRatio"]
    if type(ratio) is not int or not 1<=ratio<=1000000000: raise ValueError("shared clock ratio")
    return dict(value)

session_descriptor=descriptor

def compatibility(local,remote):
    a,b=descriptor(local),descriptor(remote)
    if a["ocean"]!=b["ocean"]: return {"allowed":False,"reason":"different_ocean","ecologyWrites":False}
    # Even exact agreement is observation-only until distributed transactions
    # and authority are implemented and accepted.
    differences=[k for k in ("biome","engine","ledger","resourceDigest","mode","clockRatio") if a[k]!=b[k]]
    return {"allowed":True,"reason":"restricted_compatibility" if differences else "matching_descriptor",
            "differences":differences,"ecologyWrites":False,"petProtection":a["mode"]!="natural" or b["mode"]!="natural"}

class Sessions:
    """Single owner, process-local leases. Reconnection creates a fresh epoch."""
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.rows={}
        self.revision=0
        self.epoch=secrets.token_hex(32)
    def expire(self):
        now=self.clock()
        for peer,row in list(self.rows.items()):
            if now>=row["deadline"]: self.remove(peer,row["session"])
    def admit(self,proof,local,remote):
        self.expire()
        if not isinstance(proof,dict) or proof.get("role")!="guest_observe" or not w.hex64(proof.get("peer")):
            raise ValueError("shared authenticated proof required")
        peer=proof["peer"];agreed=w.validate_offer(proof["agreed"])
        if agreed["capabilities"] not in (list(w.CAPABILITIES),list(w.SUPPORTED),list(w.EXTENDED)): raise ValueError("shared capability")
        if w.PROJECTION_CAP in agreed["capabilities"] and agreed["maxFrameBytes"]<4096: raise ValueError("shared projection frame budget")
        if peer in self.rows or len(self.rows)>=w.MAX_PEERS: raise ValueError("shared session busy")
        result=compatibility(local,remote)
        if not result["allowed"]: raise ValueError(result["reason"])
        token=secrets.token_hex(32)
        self.rows[peer]={"session":token,"sequence":0,"deadline":self.clock()+agreed["leaseSeconds"],"agreed":dict(agreed),"compatibility":result,"descriptor":session_descriptor(remote)}
        self.revision+=1
        return token
    def heartbeat(self,peer,session,sequence):
        self.expire()
        row=self.rows.get(peer)
        if row is None or session!=row["session"] or type(sequence) is not int or sequence!=row["sequence"]+1 or sequence>=2**53:
            return False
        row["sequence"]=sequence
        row["deadline"]=self.clock()+row["agreed"]["leaseSeconds"]
        return True
    def remove(self,peer,session):
        row=self.rows.get(peer)
        if row is None or session!=row["session"]: return False
        del self.rows[peer];self.revision+=1
        return True
    def clear(self):
        self.rows.clear();self.revision+=1;self.epoch=secrets.token_hex(32)
    def status(self):
        self.expire()
        return {"version":1,"epoch":self.epoch,"revision":self.revision,"members":len(self.rows),"ecologyWrites":False}
