"""Opt-in private runtime telemetry. No credential, network address, SDP or viewer ID."""
import json
import os
import time
import math
from pathlib import Path

PEER_NUMBERS=("captureFrames","captureDropped","captureFps","captureReadbackUs",
              "encoderOutputFrames","rtpOutputPackets","captureProgressAgeMs",
              "encoderProgressAgeMs","rtpProgressAgeMs","sharedEncoderFrames",
              "peerQueueDepth","peerQueueDrops","width","height","bitrateKbps")
PEER_STATES={"source":("test","aquarium"),"encoder":("software","v4l2"),
             "iceConnection":("new","checking","connected","completed","failed","disconnected","closed","unknown"),
             "peerConnection":("new","connecting","connected","disconnected","failed","closed","unknown"),
             "dtls":("new","connecting","connected","closed","failed","unknown")}

def snapshot(service):
    children=getattr(service,"children",None)
    services=[service] if children is None else [service.exclusive,*children.values()]
    peers=[]
    retiring=0
    for child in services:
        retiring+=int(child.retiring is not None)
        p=child.peer
        if not p:
            continue
        d=child.diagnostics(p)
        row={"startedMonotonic":round(p["started"],3)}
        row.update({k:d[k] for k in PEER_NUMBERS if type(d.get(k)) in (int,float) and math.isfinite(d[k])})
        row.update({k:d[k] for k,allowed in PEER_STATES.items() if d.get(k) in allowed})
        peers.append(row)
    cap=service.capabilities()
    hub=getattr(service,"hub",None)
    result={"timestamp":time.time(),"monotonic":time.monotonic(),
            "activeViewers":len(peers),"retiringPeers":retiring,
            "encoderInstances":int(hub.pipeline is not None) if hub is not None else
                int(bool(peers and peers[0].get("source")=="aquarium")),
            "sharedMedia":cap.get("sharedMedia") is True,
            "mediaBusy":cap.get("mediaBusy") is True,"peers":peers}
    try:
        status=Path("/proc/self/status").read_text()
        for line in status.splitlines():
            if line.startswith(("VmRSS:","Threads:")):
                k,v,*_=line.split()
                result["rssKiB" if k=="VmRSS:" else "threads"]=int(v)
        result["openFDs"]=len(list(Path("/proc/self/fd").iterdir()))
    except (OSError,ValueError):
        pass
    return result

class EvidenceSampler:
    def __init__(self,runtime,clock=time.monotonic):
        self.root=Path(runtime)
        self.clock=clock
        self.last=-10
    def tick(self,service):
        now=self.clock()
        if now-self.last<5:
            return
        self.last=now
        data=snapshot(service)
        # Ephemeral telemetry: no persistent fsync in the GLib owner.
        temp=self.root/".liveview-health.tmp"
        try:
            with temp.open("w") as f:
                json.dump(data,f,allow_nan=False,separators=(",",":"))
            os.replace(temp,self.root/"liveview-health.json")
        finally:
            temp.unlink(missing_ok=True)
