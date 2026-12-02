"""Read-only physical observation soak. Exercise capture/browser/follow manually.
No synthetic metrics; insufficient samples or activity cannot pass."""
import argparse
import json
import math
import time
import hashlib
import os
import platform
import subprocess
from tools.observe_access import private_runtime,read_health
from pathlib import Path

def number(x,lo=0):
    return type(x) in (int,float) and math.isfinite(x) and x>=lo

def evaluate(samples, *, minimum_seconds=1800, min_fps=20, max_temp=80, max_memory_growth=64*1024*1024):
    failures=[]
    if len(samples)<2 or not all(isinstance(s,dict) for s in samples): return {"pass":False,"failures":["insufficient samples"]}
    keys=("timestamp","fps","memoryBytes","rssBytes","temperatureTenths","thermalLevel","memoryLevel","saveErrors","completedSimSteps","droppedSimSeconds")
    budgets=("readbackAttempts","readbackRejected","readbackMaxUs","savedStills","browserReads","browserReady","browserMaxUs","timelineItems","thumbnailPixels")
    for s in samples:
        obs=s.get("observation")
        b=obs.get("budget") if isinstance(obs,dict) else None
        if not isinstance(b,dict): return {"pass":False,"failures":["missing budget"]}
        if any(not number(s.get(k)) for k in keys) or any(not number(b.get(k)) for k in budgets):
            return {"pass":False,"failures":["invalid or missing real health metrics"]}
        if any(type(b.get(k)) is not bool for k in ("stillPending","stillWorker","browserWorker","browserOpen")):
            return {"pass":False,"failures":["invalid worker metrics"]}
    start,end=samples[0],samples[-1]
    if type(start.get("enginePid")) is not int or start["enginePid"]<=0 or not isinstance(start.get("worldScope"),dict):
        return {"pass":False,"failures":["invalid runtime identity"]}
    duration=end["timestamp"]-start["timestamp"]
    if duration<minimum_seconds or any(not 0<b["timestamp"]-a["timestamp"]<=10 for a,b in zip(samples,samples[1:])):
        failures.append("duration or heartbeat gap")
    if any(s.get("enginePid")!=start.get("enginePid") or s.get("worldScope")!=start.get("worldScope") for s in samples) or not start.get("worldScope"):
        failures.append("world or renderer changed")
    if end["completedSimSteps"]<=start["completedSimSteps"]: failures.append("ecology did not advance")
    if any(b["completedSimSteps"]<a["completedSimSteps"] or b["droppedSimSeconds"]<a["droppedSimSeconds"] or b["saveErrors"]<a["saveErrors"] for a,b in zip(samples,samples[1:])): failures.append("engine counter regression")
    if end["saveErrors"]!=start["saveErrors"]: failures.append("save errors")
    if any(type(s.get("throttled")) is not int or s["throttled"]<0 or s["throttled"]&15 for s in samples): failures.append("active undervoltage/throttling or unavailable flags")
    if any(not isinstance(s.get("displayV1"),dict) or s["displayV1"].get("renderSuspended") is not False for s in samples): failures.append("display suspended or unavailable")
    fps=sorted(s["fps"] for s in samples)
    p05=fps[int((len(fps)-1)*.05)]
    if p05<min_fps: failures.append("p05 fps")
    if any(s["temperatureTenths"]<=0 or s["temperatureTenths"]>max_temp*10 or s["thermalLevel"]>0 or s["memoryLevel"]>0 for s in samples):
        failures.append("thermal/memory pressure or unavailable temperature")
    growth=max(s["memoryBytes"] for s in samples)-start["memoryBytes"]
    rss_growth=max(s["rssBytes"] for s in samples)-start["rssBytes"]
    if max(growth,rss_growth)>max_memory_growth: failures.append("memory growth")
    if end["droppedSimSeconds"]-start["droppedSimSeconds"]>duration*.01: failures.append("simulation time lost")
    bb=[s["observation"]["budget"] for s in samples]
    for a,b in zip(bb,bb[1:]):
        if any(b[k]<a[k] for k in ("readbackAttempts","readbackRejected","readbackMaxUs","savedStills","browserReads","browserReady","browserMaxUs")):
            failures.append("counter regression");break
    if any(b["savedStills"]>b["readbackAttempts"] or b["browserReady"]>b["browserReads"] for b in bb): failures.append("inconsistent activity counters")
    if bb[-1]["savedStills"]-bb[0]["savedStills"]<3 or bb[-1]["browserReady"]-bb[0]["browserReady"]<3:
        failures.append("insufficient real capture/browser activity")
    if any(b["readbackMaxUs"]>100000 or b["browserMaxUs"]>5500000 or b["timelineItems"]>32 or b["thumbnailPixels"]>192*108 or (b["stillWorker"] and b["browserWorker"]) for b in bb):
        failures.append("observation resource bounds")
    return {"pass":not failures,"durationSeconds":duration,"samples":len(samples),"p05Fps":p05,"memoryGrowthBytes":growth,"rssGrowthBytes":rss_growth,"maxTemperatureC":max(s["temperatureTenths"] for s in samples)/10,"failures":failures}

def renderer_rss(pid):
    if type(pid) is not int or pid<=0: raise ValueError("invalid renderer PID")
    for line in (Path("/proc")/str(pid)/"status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])*1024
    raise ValueError("renderer RSS unavailable")

def compact_sample(h):
    keys=("timestamp","fps","memoryBytes","temperatureTenths","thermalLevel","memoryLevel","saveErrors","completedSimSteps","droppedSimSeconds","enginePid","worldScope","throttled")
    sample={k:h.get(k) for k in keys}
    sample["displayV1"]={"renderSuspended":h.get("displayV1",{}).get("renderSuspended")}
    sample["observation"]={"budget":h.get("observation",{}).get("budget",{})}
    sample["rssBytes"]=renderer_rss(h.get("enginePid"))
    return sample

def provenance():
    try:
        revision=subprocess.check_output(["git","rev-parse","HEAD"],text=True,timeout=3).strip()
    except (OSError,subprocess.SubprocessError): revision=None
    try: board=Path("/proc/device-tree/model").read_bytes().decode("utf-8").rstrip("\x00")
    except (OSError,UnicodeError): board=None
    return {"revision":revision,"board":board,"architecture":platform.machine()}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--health",type=Path,required=True)
    p.add_argument("--duration",type=int,default=1800)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--samples",type=Path,required=True,help="exclusive-create compact measured JSONL")
    p.add_argument("--min-fps",type=float,default=20)
    p.add_argument("--max-temp",type=float,default=80)
    args=p.parse_args()
    if not 60<=args.duration<=86400 or not 1<=args.min_fps<=120 or not 30<=args.max_temp<=85:
        p.error("invalid soak budget")
    if args.health.name!="health.json": p.error("--health must point to renderer health.json")
    root=private_runtime(args.health.parent)
    if args.output.exists() or args.samples.exists() or args.output.absolute()==args.samples.absolute(): p.error("new distinct evidence files required")
    samples=[]
    digest=hashlib.sha256()
    until=time.monotonic()+args.duration+6
    with args.samples.open("xb") as evidence:
        os.chmod(args.samples,0o600)
        while time.monotonic()<until:
            try:
                value,_=read_health(root)
                stamp=value.get("timestamp")
                if number(stamp) and (not samples or stamp>samples[-1]["timestamp"]):
                    sample=compact_sample(value)
                    raw=(json.dumps(sample,allow_nan=False,separators=(",",":"))+"\n").encode()
                    evidence.write(raw);evidence.flush();digest.update(raw)
                    samples.append(sample)
            except (OSError,ValueError,AttributeError,TypeError): pass
            time.sleep(2)
    result=evaluate(samples,minimum_seconds=args.duration,min_fps=args.min_fps,max_temp=args.max_temp)
    result.update(version=1,source="physical_renderer_health",provenance=provenance(),samplesSha256=digest.hexdigest(),limits={"durationSeconds":args.duration,"minP05Fps":args.min_fps,"maxTemperatureC":args.max_temp,"maxMemoryGrowthBytes":64*1024*1024})
    with args.output.open("x") as out:
        os.chmod(args.output,0o600)
        json.dump(result,out,indent=2,allow_nan=False)
    print(json.dumps(result))
    raise SystemExit(0 if result["pass"] else 1)

if __name__=="__main__": main()
