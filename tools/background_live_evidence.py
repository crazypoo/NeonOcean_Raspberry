"""Read-only multi-world telemetry collection; no automatic production certification."""
import argparse
import json
import math
import os
import platform
import re
import time
from pathlib import Path
from deployment.diagnostics import safe_health
from deployment.background_admission import effective_rows

def read_json(path):
    with Path(path).open("rb") as stream: data=stream.read(65537)
    if len(data)>65536: raise ValueError("oversized telemetry")
    value=json.loads(data)
    if not isinstance(value,dict): raise ValueError("telemetry shape")
    return value

def process_metrics(pid):
    if type(pid) is not int or pid<=0: return {}
    result={}
    try:
        # Kernel process start time guards against PID reuse during long soaks.
        stat=Path(f"/proc/{pid}/stat").read_text().rsplit(")",1)[1].split()
        result["startTicks"]=int(stat[19])
        result["pid"]=pid
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"): result["rssKiB"]=int(line.split()[1])
        for line in Path(f"/proc/{pid}/io").read_text().splitlines():
            key,value=line.split(":")
            if key in ("read_bytes","write_bytes"): result[key]=int(value)
    except (OSError,ValueError,IndexError): return {}
    return result

def sample(runtime):
    runtime=Path(runtime)
    plan_path=runtime/"background-plan.json"
    if not 0<=time.time()-plan_path.stat().st_mtime<=8: raise ValueError("stale admission plan")
    plan=read_json(plan_path)
    health=safe_health(runtime/"health.json")
    raw=read_json(runtime/"health.json")
    rows=effective_rows(runtime,plan.get("session"),plan.get("active"),plan.get("revision"))
    return {"monotonic":time.monotonic(),"wall":time.time(),"active":plan.get("active"),"revision":plan.get("revision"),"session":plan.get("session"),"foreground":health,"background":rows,"process":process_metrics(raw.get("enginePid"))}

def evaluate(samples,seconds):
    if len(samples)<2: return False
    base=samples[0]
    if not base["session"] or not base["background"]: return False
    if samples[-1]["monotonic"]-base["monotonic"]<seconds: return False
    keys=set(base["background"])
    prior=None
    previous_time=None
    process_identity=(base["process"].get("pid"),base["process"].get("startTicks"))
    if any(type(x) is not int or x<=0 for x in process_identity): return False
    for row in samples:
        if row["session"]!=base["session"] or row["active"]!=base["active"] or row["revision"]!=base["revision"] or set(row["background"])!=keys: return False
        if previous_time is not None and not 0<row["monotonic"]-previous_time<=45: return False
        previous_time=row["monotonic"]
        if (row["process"].get("pid"),row["process"].get("startTicks"))!=process_identity: return False
        front=row["foreground"]
        if front.get("stale") is not False or front.get("saveErrors")!=0 or front.get("displayV1",{}).get("headless") is not False or not row["process"].get("rssKiB"): return False
        if any(b.get("state")!="background" or b.get("saveErrors")!=0 for b in row["background"].values()): return False
        if any(type(front.get(k)) not in (int,float) or not math.isfinite(front[k]) or front[k]<0 for k in ("fps","frameP95Ms","temperatureTenths","population")): return False
        if front["fps"]<=0 or front["population"]<=0 or any(type(b.get("population")) is not int or b["population"]<=0 for b in row["background"].values()): return False
        counters=[front.get("completedSimSteps")]+[row["background"][key].get("completedTicks") for key in sorted(keys)]
        if any(type(n) not in (int,float) or not math.isfinite(n) or n<0 for n in counters): return False
        # A continuously active context must progress every observation interval.
        if prior is not None and any(a<=b for a,b in zip(counters,prior)): return False
        prior=counters
    return all(a>b for a,b in zip(prior,[base["foreground"]["completedSimSteps"]]+[base["background"][key]["completedTicks"] for key in sorted(keys)]))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runtime",type=Path,required=True)
    p.add_argument("--sha",required=True)
    p.add_argument("--hours",type=int,choices=(1,72,168),default=1)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if not re.fullmatch("[0-9a-f]{40}",a.sha): p.error("source SHA")
    samples=[]
    start=time.monotonic()
    seconds=a.hours*3600
    with a.output.open("x") as out:
        out.write(json.dumps({"version":1,"kind":"physical_candidate_unverified","sourceCommit":a.sha,"architecture":platform.machine(),"requestedHours":a.hours,"productionCertified":False})+"\n")
        out.flush()
        while True:
            try: row=sample(a.runtime)
            except (OSError,ValueError,TypeError,KeyError):
                out.write(json.dumps({"error":"sample_unavailable","monotonic":time.monotonic()})+"\n");out.flush()
                raise SystemExit("incomplete telemetry; no certification")
            samples.append(row)
            out.write(json.dumps(row,allow_nan=False)+"\n");out.flush()
            if time.monotonic()-start>=seconds: break
            time.sleep(30)
        ok=evaluate(samples,seconds-1)
        out.write(json.dumps({"samples":len(samples),"continuousProgressEvidence":ok,"physicalAcceptance":"manual_review_required","productionCertified":False})+"\n")
    if not ok: raise SystemExit("continuity checks failed")
if __name__=="__main__": main()
