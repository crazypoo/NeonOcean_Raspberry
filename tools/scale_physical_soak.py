"""Read-only physical runtime sampling. Run on the actual target device.
Never changes service settings or grants expanded capacity.
"""
import argparse
import json
import math
import os
import platform
import time
from pathlib import Path

FIELDS=("enginePid","timestamp","population","fps","tickMs","frameStats","simDebtSeconds","droppedSimSeconds","droppedFrameSeconds","droppedWorkerSeconds","memoryBytes","temperatureTenths","throttled","quality","nativeBackend","saveErrors","completedSimSteps")
def read_sample(health):
    raw=json.loads(health.read_text())
    age=time.time()-float(raw["timestamp"])
    if age< -5 or age>15:
        raise ValueError("stale health")
    pid=raw["enginePid"]
    if type(pid) is not int or pid<=0:
        raise ValueError("bad pid")
    lines=Path(f"/proc/{pid}/status").read_text().splitlines()
    rss=next(int(line.split()[1]) for line in lines if line.startswith("VmRSS:"))
    result={k:raw[k] for k in FIELDS}
    counts=raw.get("populationCounts",{})
    if not isinstance(counts,dict) or type(counts.get("individualCount")) is not int or type(counts.get("proxyCount")) is not int:
        raise ValueError("missing resident count evidence")
    if counts["individualCount"]<0 or counts["proxyCount"]<0 or counts["individualCount"]+counts["proxyCount"]!=raw["population"]:
        raise ValueError("population sampling mismatch")
    result["individualCount"]=counts["individualCount"]
    result["proxyCount"]=counts["proxyCount"]
    result["rssKiB"]=rss
    result["processStartTicks"]=Path(f"/proc/{pid}/stat").read_text().rsplit(")",1)[1].split()[19]
    return result

def collect(path,output,hours,interval,revision):
    # Exclusive create prevents appending unrelated runs or overwriting evidence.
    start=time.monotonic()
    boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    with output.open("x") as dest:
        def emit(row):
            dest.write(json.dumps(row,allow_nan=False,sort_keys=True)+"\n")
            dest.flush()
            os.fsync(dest.fileno())
        model=Path("/proc/device-tree/model")
        emit({"kind":"header","schemaVersion":1,"hours":hours,"interval":interval,"revision":revision,"architecture":platform.machine(),"model":model.read_bytes().decode(errors="replace").strip("\x00") if model.exists() else "unknown","bootId":boot})
        i=0
        while True:
            elapsed=time.monotonic()-start
            row={"kind":"sample","index":i,"elapsed":elapsed,"wall":time.time()}
            try:
                row.update(read_sample(path))
            except (OSError,ValueError,KeyError,TypeError,StopIteration) as exc:
                row["error"]=str(exc)
            emit(row)
            if elapsed>=hours*3600:
                break
            i+=1
            time.sleep(max(0,min(i*interval,hours*3600)-(time.monotonic()-start)))
        emit({"kind":"end","samples":i+1,"elapsed":time.monotonic()-start})

def summarize(rows):
    if len(rows)<3 or rows[0].get("kind")!="header" or rows[-1].get("kind")!="end":
        raise ValueError("incomplete physical run")
    h=rows[0]; s=rows[1:-1]; end=rows[-1]
    hours=h.get("hours"); interval=h.get("interval")
    if hours not in (72,168) or type(interval) is not int or not 10<=interval<=60:
        raise ValueError("unsupported soak")
    duration=hours*3600
    if len(s)!=end.get("samples") or end.get("elapsed",0)<duration or s[-1].get("elapsed",0)<duration:
        raise ValueError("incomplete duration")
    if any(row.get("kind")!="sample" or row.get("index")!=i for i,row in enumerate(s)):
        raise ValueError("sample gap")
    elapsed=[row["elapsed"] for row in s]
    if any(not math.isfinite(x) for x in elapsed) or elapsed[0]>interval or any(not 0<b-a<=interval*1.5 for a,b in zip(elapsed,elapsed[1:])):
        raise ValueError("sampling gap")
    errors=[row for row in s if "error" in row]
    ok=[row for row in s if "error" not in row]
    for row in ok:
        if any(type(row.get(k)) is not int or row[k]<0 for k in ("individualCount","proxyCount","population","rssKiB","saveErrors")) or row["individualCount"]+row["proxyCount"]!=row["population"]:
            raise ValueError("invalid resident or resource sample")
        for key in ("fps","tickMs","simDebtSeconds","droppedSimSeconds","temperatureTenths"):
            if type(row.get(key)) not in (int,float) or not math.isfinite(row[key]) or row[key]<0:
                raise ValueError("invalid physical sample "+key)
    if not ok:
        raise ValueError("no successful samples")
    identities={(row["enginePid"],row["processStartTicks"]) for row in ok}
    mem=[row["rssKiB"] for row in ok]
    return {"kind":"physical_soak_summary","hours":hours,"samples":len(s),"sampleErrors":len(errors),"processIdentities":len(identities),"minIndividualCount":min(row["individualCount"] for row in ok),"maxIndividualCount":max(row["individualCount"] for row in ok),"maxProxyCount":max(row["proxyCount"] for row in ok),"minPopulation":min(row["population"] for row in ok),"maxPopulation":max(row["population"] for row in ok),"minFps":min(row["fps"] for row in ok),"maxTickMs":max(row["tickMs"] for row in ok),"maxTickDebtSeconds":max(row["simDebtSeconds"] for row in ok),"maxRssKiB":max(mem),"rssStartKiB":mem[0],"rssEndKiB":mem[-1],"maxTemperatureTenths":max(row["temperatureTenths"] for row in ok),"maxSaveErrors":max(row["saveErrors"] for row in ok),"droppedSimSecondsDelta":ok[-1]["droppedSimSeconds"]-ok[0]["droppedSimSeconds"],"revision":h["revision"],"model":h["model"],"architecture":h["architecture"],"completeUninterrupted":not errors and len(identities)==1 and all(b["droppedSimSeconds"]>=a["droppedSimSeconds"] and b["saveErrors"]>=a["saveErrors"] for a,b in zip(ok,ok[1:])),"releaseCertified":False}

def main():
    p=argparse.ArgumentParser()
    subs=p.add_subparsers(dest="op",required=True)
    c=subs.add_parser("collect")
    c.add_argument("--health",type=Path,required=True)
    c.add_argument("--output",type=Path,required=True)
    c.add_argument("--hours",type=int,choices=(72,168),required=True)
    c.add_argument("--interval",type=int,choices=range(10,61),default=60)
    c.add_argument("--revision",required=True)
    v=subs.add_parser("summarize")
    v.add_argument("input",type=Path)
    a=p.parse_args()
    if a.op=="collect":
        collect(a.health,a.output,a.hours,a.interval,a.revision)
    else:
        print(json.dumps(summarize([json.loads(x) for x in a.input.read_text().splitlines()]),allow_nan=False,sort_keys=True))
if __name__=="__main__":
    main()
