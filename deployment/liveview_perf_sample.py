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

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--runtime",required=True)
    parser.add_argument("--seconds",type=int,default=60)
    args=parser.parse_args()
    if not 10<=args.seconds<=600:
        parser.error("seconds must be 10..600")
    print(json.dumps(sample(args.runtime,args.seconds),indent=2))
