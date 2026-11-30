"""Read existing engine health only. Compare identical world and graphics settings."""
import argparse
import json
import math
import statistics
import time
from pathlib import Path

KEYS=("fps","simFrameMs","drawCpuMs","tickMs","temperatureTenths","memoryBytes","droppedSimSeconds","completedSimSteps")

def sample(runtime,seconds):
    file=Path(runtime)/"health.json"
    samples=[]
    last=None
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        try:
            if file.stat().st_size<=65536:
                d=json.loads(file.read_text())
                stamp=d.get("timestamp")
                if isinstance(stamp,(float,int)) and stamp!=last and abs(time.time()-stamp)<6:
                    row={k:float(d[k]) for k in KEYS}
                    if all(math.isfinite(v) for v in row.values()):
                        row["timestamp"]=stamp
                        samples.append(row)
                        last=stamp
        except (OSError,ValueError,KeyError,TypeError):
            pass
        time.sleep(1)
    if len(samples)<3:
        raise SystemExit("Insufficient fresh engine health samples")
    def summary(key):
        a=sorted(row[key] for row in samples)
        return {"p50":round(statistics.median(a),3),"p95":round(a[math.ceil(len(a)*.95)-1],3),
                "min":round(a[0],3),"max":round(a[-1],3)}
    return {"samples":len(samples),"sampleSeconds":samples[-1]["timestamp"]-samples[0]["timestamp"],
            "metrics":{k:summary(k) for k in KEYS[:-2]},
            "droppedSimSecondsDelta":samples[-1]["droppedSimSeconds"]-samples[0]["droppedSimSeconds"],
            "completedSimStepsDelta":samples[-1]["completedSimSteps"]-samples[0]["completedSimSteps"]}

def compare(baseline,viewing):
    """Compare like-for-like runs; caller must ensure identical world/settings.
    No claim of scientific equivalence from scalar performance alone.
    """
    def numeric(d,key):
        value=d[key]
        if type(value) not in (int,float) or not math.isfinite(value) or value<0:
            raise ValueError("invalid performance metric "+key)
        return value
    a=numeric(baseline["metrics"]["fps"],"p50")
    b=numeric(viewing["metrics"]["fps"],"p50")
    if a<=0:
        raise ValueError("baseline FPS must be positive")
    sa=numeric(baseline,"sampleSeconds")
    sb=numeric(viewing,"sampleSeconds")
    if min(sa,sb)<=0 or abs(sa-sb)>max(sa,sb)*.2:
        raise ValueError("sample durations not comparable")
    loss=max(0,(a-b)/a*100)
    drop_a=numeric(baseline,"droppedSimSecondsDelta")/sa
    drop_b=numeric(viewing,"droppedSimSecondsDelta")/sb
    step_a=numeric(baseline,"completedSimStepsDelta")/sa
    step_b=numeric(viewing,"completedSimStepsDelta")/sb
    return {"baselineMedianFps":a,"viewingMedianFps":b,"medianFpsLossPercent":round(loss,3),
            "fpsBudgetPass":loss<=10,"baselineDroppedSimSecondsPerSecond":round(drop_a,6),
            "viewingDroppedSimSecondsPerSecond":round(drop_b,6),
            "baselineStepsPerSecond":round(step_a,3),"viewingStepsPerSecond":round(step_b,3),
            "simDropBudgetPass":drop_b<=drop_a+.001,
            "stepThroughputBudgetPass":step_a>0 and step_b>=step_a*.95,
            "scientificEquivalenceVerified":False,
            "note":"Scalar comparison only; same-world settings and deterministic ecology acceptance are separate."}

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--runtime")
    parser.add_argument("--seconds",type=int,default=60)
    parser.add_argument("--compare",nargs=2,metavar=("BASELINE","VIEWING"))
    args=parser.parse_args()
    if args.compare:
        try:
            reports=[]
            for path in args.compare:
                with open(path,"rb") as f:
                    raw=f.read(65537)
                if len(raw)>65536:
                    raise ValueError("performance report too large")
                reports.append(json.loads(raw))
            result=compare(*reports)
        except (ValueError,KeyError,TypeError,OSError) as exc:
            parser.error(str(exc))
        print(json.dumps(result,indent=2))
        raise SystemExit(0 if all(result[k] for k in ("fpsBudgetPass","simDropBudgetPass","stepThroughputBudgetPass")) else 1)
    if not args.runtime:
        parser.error("--runtime required for sampling")
    if not 10<=args.seconds<=600:
        parser.error("seconds must be 10..600")
    print(json.dumps(sample(args.runtime,args.seconds),indent=2))
