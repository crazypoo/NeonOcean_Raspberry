"""Owner-only presentation commands through the existing scene write lane.

Queue acknowledgement is not proof of camera application. Commands are short
lived and bound to a foreground world and the currently running renderer PID.
No persistent ecology write, no retry, no raw health or target exposure.
"""
import json
import math
import time
import uuid
from pathlib import Path
from .neonpack import atomic_json
from .world_observation import read_observation

def validate(cmd,scope):
    base={"op","worldId","worldEpoch","mode"}
    mode=cmd.get("mode")
    if set(cmd)!=(base|{"uuid"} if mode=="follow" else base) or cmd.get("op")!="observe_camera_v1":
        raise ValueError("camera envelope")
    if any(type(cmd.get(k)) is not type(v) or cmd.get(k)!=v for k,v in scope.items()) or set(scope)!={"worldId","worldEpoch"}:
        raise ValueError("camera scope")
    if mode not in ("manual","auto","follow"):
        raise ValueError("camera mode")
    if mode=="follow":
        uid=cmd["uuid"]
        if not isinstance(uid,str) or len(uid)!=36 or str(uuid.UUID(uid))!=uid.lower():
            raise ValueError("camera UUID")

def queue(runtime,manifest,cmd,now=None):
    now=time.time() if now is None else now
    scope={"worldId":manifest["active"],"worldEpoch":manifest.get("activationEpoch",manifest["revision"])}
    validate(cmd,scope)
    if not runtime: raise ValueError("camera unavailable")
    root=Path(runtime)
    observation=read_observation(manifest,root,now)
    if not observation or not observation["frameReady"]:
        raise ValueError("camera unavailable")
    with (root/"health.json").open("rb") as stream: raw=stream.read(65537)
    if len(raw)>65536: raise ValueError("camera health budget")
    h=json.loads(raw)
    pid=h.get("enginePid")
    if type(pid) is not int or pid<=0 or h.get("worldScope")!=scope or h.get("frameWorldScope")!=scope:
        raise ValueError("camera renderer")
    if type(h.get("timestamp")) not in (int,float) or not math.isfinite(h["timestamp"]) or not 0<=now-h["timestamp"]<=5:
        raise ValueError("camera stale")
    path=root/"observe-camera.json"
    if path.is_file():
        with path.open("rb") as stream: previous=stream.read(2049)
        try: last=json.loads(previous) if len(previous)<=2048 else {}
        except ValueError: last={}
        if isinstance(last,dict) and last.get("enginePid")==pid and type(last.get("issuedAt")) in (int,float) and 0<=now-last["issuedAt"]<3:
            raise ValueError("camera busy")
    token=uuid.uuid4().hex
    atomic_json(path,{"version":1,**scope,"mode":cmd["mode"],"uuid":cmd.get("uuid",""),"enginePid":pid,"issuedAt":now,"request":token})
    return {"version":1,**scope,"request":token,"queued":True}
