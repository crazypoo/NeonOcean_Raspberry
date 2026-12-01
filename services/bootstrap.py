"""First-world provisioning. Only a bound owner may authorize an immutable request.
A committed SQLite snapshot, not a marker or a paired phone, defines initialization.
"""
import hashlib
import json
import sqlite3
import uuid
from pathlib import Path
from .neonpack import atomic_json, canonical, strict_json
from .world_store import WorldStore
from . import ocean_catalog, scale_founders

# The catalog describes intended ecosystems, not verified runtime ecosystems.
# Explicit provisional regions; all fifteen have bounded game seed presets.
STARTERS = frozenset(["pacific_reef","atlantic_reef","indian_reef","indian_seagrass","pacific_kelp","atlantic_shelf","pacific_deep","atlantic_deep","indian_deep","arctic_ice","arctic_shelf","southern_ice","southern_shelf","southern_open","arctic_deep"])
MODES = ("view","pet","natural")
REQUEST_FILE = "bootstrap-request.json"

def config_valid(config):
    required={"oceanId","biomeId","catalogVersion","mode","timeScale","acceptProvisional"}
    if not isinstance(config,dict) or not required<=set(config)<=required|{"ventField","initialCount","worldCapacity"}:
        raise ValueError("bootstrap config fields")
    if type(config["catalogVersion"]) is not int or config["catalogVersion"]!=1 or type(config["timeScale"]) is not int or not 1<=config["timeScale"]<=365:
        raise ValueError("bootstrap version or scale")
    if config["mode"] not in MODES or config["acceptProvisional"] is not True:
        raise ValueError("bootstrap mode or acknowledgement")
    if not isinstance(config["biomeId"],str) or not isinstance(config["oceanId"],str):
        raise ValueError("bootstrap region")
    b=ocean_catalog.query({"op":"ocean_biome","biomeId":config["biomeId"]})["biome"]
    if b["oceanId"]!=config["oceanId"]:
        raise ValueError("bootstrap ocean mismatch")
    if "ventField" in config and (config["ventField"] is not True or config["mode"]!="natural" or not b.get("runtime",{}).get("ventFieldAvailable")):
        raise ValueError("vent field requires a supported natural deep preset")
    if config.get("ventField") is True:
        # Preview and generation share the same explicit founding cohort.
        # Catalog baseline and ordinary deep worlds remain unchanged.
        b["seedPopulation"]["tube_worm"]=3
        b["seedCapacity"]=sum(b["seedPopulation"].values())
    if "worldCapacity" in config and "initialCount" not in config:
        raise ValueError("worldCapacity requires initialCount")
    if "initialCount" in config:
        p=scale_founders.plan(b["seedPopulation"],config["initialCount"],config.get("worldCapacity",scale_founders.RELEASE_RESIDENTS))
        b["scalePlan"]=p
        b["seedPopulation"]=p["population"]
        b["seedCapacity"]=p["plannedSlots"]
    return b

def token(config):
    return hashlib.sha256(canonical(config)).hexdigest()

def valid_request_id(value):
    try:
        return isinstance(value,str) and str(uuid.UUID(value))==value
    except (ValueError,AttributeError):
        return False

class Bootstrap:
    def __init__(self,root,binding=None,settings=None):
        self.root=Path(root)
        self.path=self.root/REQUEST_FILE
        self.binding=binding
        self.settings=settings
        self._committed=None

    def snapshot(self):
        if not (self.root/"world.sqlite3").exists():
            return {}
        store=WorldStore(self.root,readonly=True)
        try:
            return store.load()
        finally:
            store.close()

    def committed_config(self):
        # The engine lock excludes local reset/restore during this process.
        if self._committed is not None:
            return self._committed
        saved=self.snapshot()
        if saved:
            self._committed=saved["data"].get("bootstrap",{})
            return self._committed
        return {}

    def pending(self):
        if not self.path.exists():
            return {}
        if self.path.stat().st_size>4096:
            raise ValueError("bootstrap request too large")
        d=strict_json(self.path.read_bytes())
        if not isinstance(d,dict) or set(d)!={"schemaVersion","requestId","config","modeRevision","lifetimeRevision"} or d["schemaVersion"]!=1 or not valid_request_id(d["requestId"]):
            raise ValueError("bootstrap request invalid")
        b=config_valid(d["config"])
        if not scale_founders.allowed(b) or not b["seedCapacity"]:
            raise ValueError("bootstrap population unavailable")
        if d["config"]["biomeId"] not in STARTERS or any(type(d[k]) is not int or not 0<=d[k]<0xffffffff for k in ("modeRevision","lifetimeRevision")):
            raise ValueError("bootstrap request unavailable")
        return d

    def status(self):
        bound=bool(self.binding and any(r[2]==2 for r in self.binding.phones()))
        try:
            saved=self.snapshot()
            if saved:
                record=saved["data"].get("bootstrap",{})
                return {"schemaVersion":1,"state":"running","ownerBound":bound,"legacyWorld":not bool(record),"requestId":record.get("requestId"),"config":record.get("config"),"snapshotId":saved["snapshotId"]}
            pending=self.pending()
        except (OSError,sqlite3.Error,ValueError,TypeError,KeyError):
            return {"schemaVersion":1,"state":"error","ownerBound":bound,"error":"world_or_request_unreadable"}
        if pending:
            return {"schemaVersion":1,"state":"generating","ownerBound":bound,"requestId":pending["requestId"],"config":pending["config"]}
        return {"schemaVersion":1,"state":"paired" if bound else "uninitialized","ownerBound":bound}

    def command(self,cmd):
        if not self.binding or not any(r[2]==2 for r in self.binding.phones()):
            raise ValueError("owner binding required")
        # The Scene service enforces the individual owner role on BLE/LAN.
        op=cmd.get("op")
        if op=="bootstrap_preview" and set(cmd)=={"op","config"}:
            state=self.status()
            if state["state"]!="paired":
                raise ValueError("world not available for configuration")
            b=config_valid(cmd["config"])
            allowed=b["id"] in STARTERS and b.get("runtime",{}).get("ready") is True and b["seedCapacity"]>0
            return {"schemaVersion":1,"state":"configuring","config":cmd["config"],"previewToken":token(cmd["config"]),"population":b["seedPopulation"],"count":b["seedCapacity"],"ready":allowed,"provisional":True,"blockedReason":None if allowed else b.get("scalePlan",{}).get("blockedReason") or "regional_runtime_pending","requirements":b["requirements"],**scale_founders.preview_fields(b)}
        if op!="bootstrap_confirm" or set(cmd)!={"op","config","previewToken","requestId"}:
            raise ValueError("bootstrap operation")
        b=config_valid(cmd["config"])
        if not valid_request_id(cmd["requestId"]) or cmd["previewToken"]!=token(cmd["config"]):
            raise ValueError("bootstrap confirmation")
        state=self.status()
        if state["state"] in ("running","generating"):
            if state.get("requestId")==cmd["requestId"] and state.get("config")==cmd["config"]:
                return state
            raise ValueError("world exists or creation already queued")
        if state["state"]!="paired" or b["id"] not in STARTERS or b.get("runtime",{}).get("ready") is not True or b["seedCapacity"]<=0 or not scale_founders.allowed(b):
            raise ValueError("bootstrap unavailable")
        mode_rev=self.settings.read_mode()["revision"] if self.settings else 0
        scale_rev=self.settings.read_lifetime()["revision"] if self.settings else 0
        if max(mode_rev,scale_rev)>=0xffffffff:
            raise ValueError("setting revision exhausted")
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        atomic_json(self.path,{"schemaVersion":1,"requestId":cmd["requestId"],"config":cmd["config"],"modeRevision":mode_rev,"lifetimeRevision":scale_rev})
        return self.status()
