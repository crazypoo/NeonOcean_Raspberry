"""Read-only physical observation soak. Exercise capture/browser/follow manually.
No synthetic metrics; insufficient samples or activity cannot pass."""
import argparse
import json
import math
import time
from pathlib import Path

def number(x,lo=0):
    return type(x) in (int,float) and math.isfinite(x) and x>=lo

def evaluate(samples, *, minimum_seconds=1800, min_fps=20, max_temp=80, max_memory_growth=64*1024*1024):
    failures=[]
    if len(samples)<2: return {"pass":False,"failures":["insufficient samples"]}
    keys=("timestamp","fps","memoryBytes","rssBytes","temperatureTenths","thermalLevel","memoryLevel","saveErrors","completedSimSteps","droppedSimSeconds")
    budgets=("readbackAttempts","readbackRejected","readbackMaxUs","savedStills","browserReads","browserReady","browserMaxUs","timelineItems","thumbnailPixels")
    for s in samples:
        b=s.get("observation",{}).get("budget",{})
        if any(not number(s.get(k)) for k in keys) or any(not number(b.get(k)) for k in budgets):
            return {"pass":False,"failures":["invalid or missing real health metrics"]}
        if any(type(b.get(k)) is not bool for k in ("stillPending","stillWorker","browserWorker","browserOpen")):
            return {"pass":False,"failures":["invalid worker metrics"]}
    start,end=samples[0],samples[-1]
    duration=end["timestamp"]-start["timestamp"]
    if duration<minimum_seconds or any(not 0<b["timestamp"]-a["timestamp"]<=10 for a,b in zip(samples,samples[1:])):
        failures.append("duration or heartbeat gap")
    if any(s.get("enginePid")!=start.get("enginePid") or s.get("worldScope")!=start.get("worldScope") for s in samples) or not start.get("worldScope"):
        failures.append("world or renderer changed")
    if end["completedSimSteps"]<=start["completedSimSteps"]: failures.append("ecology did not advance")
    if end["saveErrors"]!=start["saveErrors"]: failures.append("save errors")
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

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--health",type=Path,required=True)
    p.add_argument("--duration",type=int,default=1800)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--min-fps",type=float,default=20)
    p.add_argument("--max-temp",type=float,default=80)
    args=p.parse_args()
    if not 60<=args.duration<=86400 or not 1<=args.min_fps<=120 or not 30<=args.max_temp<=85:
        p.error("invalid soak budget")
    samples=[]
    until=time.monotonic()+args.duration+6
    while time.monotonic()<until:
        try:
            if args.health.stat().st_size<=262144:
                value=json.loads(args.health.read_text())
                stamp=value.get("timestamp")
                if number(stamp) and abs(time.time()-stamp)<=10 and (not samples or stamp>samples[-1]["timestamp"]):
                    value["rssBytes"]=renderer_rss(value.get("enginePid"))
                    samples.append(value)
        except (OSError,ValueError,AttributeError): pass
        time.sleep(2)
    result=evaluate(samples,minimum_seconds=args.duration,min_fps=args.min_fps,max_temp=args.max_temp)
    with args.output.open("x") as out: json.dump(result,out,indent=2,allow_nan=False)
    print(json.dumps(result))
    raise SystemExit(0 if result["pass"] else 1)

if __name__=="__main__": main()
