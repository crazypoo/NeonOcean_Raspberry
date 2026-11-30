"""Explicit foreground Pi acceptance recorder. Not a synthetic pass or CI substitute."""
import argparse
import json
import math
import re
import time
from pathlib import Path
from deployment.diagnostics import safe_health

def read_media(path,now):
    try:
        with path.open("rb") as f:
            raw=f.read(32769)
        if len(raw)>32768:
            return {}
        d=json.loads(raw)
        if isinstance(d,dict) and 0<=now-d["timestamp"]<=12:
            return d
    except (OSError,ValueError,TypeError,KeyError):
        pass
    return {}

def collect(runtime,output,seconds,viewers,source_sha):
    root=Path(runtime)
    start=time.monotonic()
    last=start
    count=missing=bad=0
    min_fps=None
    max_rss=max_fds=max_threads=0
    progress={}
    seen=set()
    max_temp=None
    dropped_start=dropped_end=None
    steps_start=steps_end=None
    # Exclusive creation; do not overwrite a prior acceptance record.
    with output.open("x") as out:
        out.write(json.dumps({"kind":"header","sourceSha":source_sha,"seconds":seconds,
                              "requiredViewers":viewers,"startedAt":time.time()})+"\n")
        try:
            while time.monotonic()-start<seconds:
                now=time.time()
                h=safe_health(root/"health.json",now)
                m=read_media(root/"liveview-health.json",now)
                if h.get("stale") is not False or not m:
                    missing+=1
                else:
                    count+=1
                    peers=m.get("peers",[])
                    if not isinstance(peers,list):
                        peers=[]
                    if len(peers)!=viewers or m.get("encoderInstances")!=1:
                        bad+=1
                    ids=set()
                    for p in peers:
                        key=p.get("startedMonotonic")
                        ids.add(key)
                        seen.add(key)
                        counter=p.get("rtpOutputPackets")
                        if (p.get("source")!="aquarium" or p.get("iceConnection") not in ("connected","completed")
                                or p.get("peerConnection")!="connected" or not isinstance(counter,int)
                                or counter<=0 or (key in progress and counter<=progress[key])
                                or p.get("rtpProgressAgeMs",999999)>5000):
                            bad+=1
                        if isinstance(counter,int):
                            progress[key]=counter
                    progress={k:v for k,v in progress.items() if k in ids}
                    fps=h.get("fps")
                    if fps is not None:
                        min_fps=fps if min_fps is None else min(min_fps,fps)
                    temp=h.get("temperatureTenths")
                    if temp is not None and temp>=0:
                        max_temp=temp if max_temp is None else max(max_temp,temp)
                    max_rss=max(max_rss,m.get("rssKiB",0))
                    max_fds=max(max_fds,m.get("openFDs",0))
                    max_threads=max(max_threads,m.get("threads",0))
                    dropped_end=h.get("droppedSimSeconds")
                    steps_end=h.get("completedSimSteps")
                    if dropped_start is None: dropped_start=dropped_end
                    if steps_start is None: steps_start=steps_end
                out.write(json.dumps({"kind":"sample","elapsedSeconds":round(time.monotonic()-start,3),
                                      "health":h,"media":m},allow_nan=False)+"\n")
                out.flush()
                last=time.monotonic()
                time.sleep(min(6,max(0,seconds-(last-start))))
        except KeyboardInterrupt:
            pass
        elapsed=time.monotonic()-start
        result={"kind":"summary","elapsedSeconds":round(elapsed,3),"requiredSeconds":seconds,
                "samples":count,"missingSamples":missing,"badMediaObservations":bad,
                "distinctPeerAttempts":len(seen),"minLocalFps":min_fps,"maxTemperatureTenths":max_temp,
                "maxMediaProcessRssKiB":max_rss,"maxMediaProcessFDs":max_fds,"maxMediaProcessThreads":max_threads,
                "droppedSimSecondsDelta":None if dropped_start is None or dropped_end is None else dropped_end-dropped_start,
                "completedSimStepsDelta":None if steps_start is None or steps_end is None else steps_end-steps_start,
                "piContinuityObserved":elapsed>=seconds and count>=max(1,int(seconds/6)-2)
                     and missing==0 and bad==0 and len(seen)==viewers,
                "iphonePlaybackVerified":False,"scientificEquivalenceVerified":False}
        out.write(json.dumps(result,allow_nan=False)+"\n")
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--runtime",required=True)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--source-sha",required=True)
    p.add_argument("--mode",choices=("smoke","playback24","coexist72"),required=True)
    p.add_argument("--viewers",type=int,choices=(1,2),default=1)
    args=p.parse_args()
    if not re.fullmatch("[0-9a-f]{40}",args.source_sha):
        p.error("full source commit SHA required")
    duration={"smoke":60,"playback24":86400,"coexist72":259200}[args.mode]
    result=collect(args.runtime,args.output,duration,args.viewers,args.source_sha)
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["piContinuityObserved"] else 1)
