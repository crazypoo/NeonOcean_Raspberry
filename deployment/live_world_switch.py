"""Opt-in same-Godot-process handover. Radio is deliberately restarted.

Caller holds supervisor and both engine locks; any uncertain post-activation
failure kills the frozen engine before rolling back the durable manifest.
"""
import json
import secrets
import time
from pathlib import Path
from services.neonpack import atomic_json

def eligible(env,background,command):
    return (env.get("NEONOCEAN_LIVE_WORLD_SWITCH")=="1" and background.enabled
            and env.get("NEONOCEAN_LIVE_CAPTURE")!="1"
            and command.get("op")=="world_switch"
            and set(background.roots)=={command.get("worldId")}
            and command.get("worldId") in background.locks)

def receipt_valid(value,request,phase):
    return (isinstance(value,dict) and value.get("version")==1
            and all(value.get(k)==request[k] for k in ("session","nonce","requestId","source","target"))
            and value.get("phase")==phase and value.get("ok") is True)

class LiveSwitch:
    def __init__(self,runtime,engine,background,worlds,env,state):
        self.runtime=Path(runtime)
        self.engine=engine
        self.background=background
        self.worlds=worlds
        self.command=state["pending"]
        self.source=state["active"]
        self.target=self.command["worldId"]
        self.revision=state["revision"]
        self.source_roots={k.lower():str(Path(env["NEONOCEAN_"+k+"_ROOT"]).resolve()) for k in ("WORLD","SCENE","ECOLOGY","OTA")}
        self.target_roots=dict(background.roots[self.target])
        self.request={"version":1,"session":background.session,"nonce":secrets.token_hex(16),"requestId":self.command["requestId"],"source":self.source,"target":self.target}
        self.before={}
        self.heads={}
        self.token=secrets.token_hex(32)

    def head(self,key):
        row=self.worlds.snapshot(key)
        if not row or row["snapshotId"]!=row["headSnapshotId"]: raise ValueError("world head unavailable")
        return row["snapshotId"]

    def phase(self,name,fields,timeout=20):
        request={**self.request,"phase":name,**fields}
        ack=self.runtime/"live-switch-ack.json"
        ack.unlink(missing_ok=True)
        atomic_json(self.runtime/"live-switch.json",request)
        end=time.monotonic()+timeout
        while self.engine.poll() is None and time.monotonic()<end:
            try:
                with ack.open("rb") as stream: raw=stream.read(8193)
                if len(raw)>8192: raise ValueError("switch receipt size")
                value=json.loads(raw)
                if receipt_valid(value,request,name): return value
                if isinstance(value,dict) and all(value.get(k)==request[k] for k in ("session","nonce","requestId","source","target","phase")) and value.get("ok") is False:
                    return None
            except (OSError,ValueError,TypeError): pass
            time.sleep(.05)
        return None

    def prepare(self):
        self.before={key:self.head(key) for key in (self.source,self.target)}
        ack=self.phase("prepare",{"revision":self.revision,"sourceRoots":self.source_roots,"targetRoots":self.target_roots})
        if not ack: return False
        self.heads={key:self.head(key) for key in (self.source,self.target)}
        return (self.heads[self.source]>self.before[self.source]
                and self.heads[self.target]>=self.before[self.target]
                and ack.get("targetHead")==self.heads[self.target])

    def activate_and_bind(self,require_frame=False):
        state=self.worlds.activate_live(self.source,self.command,self.revision,self.heads)
        ack=self.phase("bind",{"revision":state["revision"],"epoch":state["activationEpoch"],
                              "sourceHead":self.heads[self.source],"targetHead":self.heads[self.target],
                              "sourceRoots":self.source_roots,"targetRoots":self.target_roots,"token":self.token})
        if not ack or ack.get("worldId")!=self.target or ack.get("worldEpoch")!=state["activationEpoch"]:
            raise ValueError("live renderer binding failed")
        if require_frame:
            ack=self.phase("verify",{"revision":state["revision"],"epoch":state["activationEpoch"]})
            if not ack or ack.get("frameWorldScope")!={"worldId":self.target,"worldEpoch":state["activationEpoch"]}:
                raise ValueError("provisional target frame failed")
        if any(self.head(k)!=v for k,v in self.heads.items()): raise ValueError("live heads changed while frozen")
        self.worlds.finish(self.target,True)

    def release(self,require_frame=False):
        state=self.worlds.read()
        last=state.get("last") or {}
        if state["active"]!=self.target or last.get("state")!="completed" or last.get("command")!=self.command:
            raise ValueError("live activation not completed")
        ack=self.phase("release",{"revision":state["revision"],"epoch":state["activationEpoch"],"requireFrame":require_frame})
        if not ack or ack.get("worldId")!=self.target or ack.get("worldEpoch")!=state["activationEpoch"]:
            raise ValueError("live release failed")
        if require_frame and ack.get("frameWorldScope")!={"worldId":self.target,"worldEpoch":state["activationEpoch"]}:
            raise ValueError("first target frame not confirmed")
        (self.runtime/"live-switch.json").unlink(missing_ok=True)
