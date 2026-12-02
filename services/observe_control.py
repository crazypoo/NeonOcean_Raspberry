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


def status(runtime,manifest,cmd,now=None):
    now=time.time() if now is None else now
    scope={"worldId":manifest["active"],"worldEpoch":manifest.get("activationEpoch",manifest["revision"])}
    if set(cmd)!={"op","worldId","worldEpoch","request"} or cmd.get("op")!="observe_camera_status_v1" or any(type(cmd.get(k)) is not type(v) or cmd.get(k)!=v for k,v in scope.items()):
        raise ValueError("camera status scope")
    token=cmd["request"]
    if not isinstance(token,str) or len(token)!=32 or any(c not in "0123456789abcdef" for c in token):
        raise ValueError("camera status token")
    reply={"version":1,**scope,"request":token,"rendered":False}
    if not runtime: return reply
    root=Path(runtime)
    obs=read_observation(manifest,root,now)
    if not obs or not obs["frameReady"]: return reply
    try:
        def read(name,limit):
            with (root/name).open("rb") as f: raw=f.read(limit+1)
            if len(raw)>limit: raise ValueError("camera receipt budget")
            return json.loads(raw)
        h=read("health.json",65536)
        receipt=read("observe-camera-rendered.json",2048)
        queued=read("observe-camera.json",2048)
        if not all(isinstance(row,dict) for row in (h,receipt,queued)): return reply
        if h.get("worldScope")!=scope or h.get("frameWorldScope")!=scope or h.get("displayV1",{}).get("renderSuspended") is True: return reply
        stamp=h.get("timestamp")
        if type(stamp) not in (float,int) or not 0<=now-stamp<=5: return reply
        if any(receipt.get(k)!=v or queued.get(k)!=v for k,v in scope.items()): return reply
        if receipt.get("version")!=1 or receipt.get("request")!=token or queued.get("request")!=token: return reply
        pid=h.get("enginePid")
        if type(pid) is not int or pid<=0 or receipt.get("enginePid")!=pid or queued.get("enginePid")!=pid: return reply
        issued,drawn=queued.get("issuedAt"),receipt.get("drawnAt")
        if type(issued) not in (int,float) or type(drawn) not in (int,float) or not 0<=drawn-issued<=3 or not 0<=now-drawn<=15: return reply
        if receipt.get("mode")!=queued.get("mode") or receipt.get("mode") not in ("manual","auto","follow"): return reply
        reply["rendered"]=True
        return reply
    except (OSError,ValueError,TypeError,AttributeError):
        return reply
