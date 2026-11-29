"""Read-only hardware soak runner. No synthetic PASS for missing heartbeats."""
import argparse
import json
import time
from pathlib import Path
from .perf_probe import collect

def run(hours, interval, output, min_fps):
    start=time.monotonic()
    deadline=start+hours*3600
    samples=failures=0
    last_timestamp=None
    last_save_errors=None
    last_dropped=None
    with Path(output).open("x",encoding="utf-8") as handle:
        while time.monotonic()<deadline:
            rows=collect()
            row=rows[0] if rows else {}
            reasons=[]
            if not row or row.get("healthAgeSeconds",999)>8 or row.get("timestamp")==last_timestamp:
                reasons.append("missing_or_stale_heartbeat")
            if row:
                if last_timestamp is not None and row.get("timestamp",0)<last_timestamp:
                    reasons.append("clock_or_engine_reset")
                last_timestamp=row.get("timestamp")
                errors=row.get("saveErrors",0)
                dropped=row.get("droppedSimSeconds",0)
                if last_save_errors is not None and errors!=last_save_errors:
                    reasons.append("save_error_counter_changed")
                if last_dropped is not None and dropped<last_dropped:
                    reasons.append("simulation_counter_reset")
                last_save_errors,last_dropped=errors,dropped
                if errors: reasons.append("save_errors")
                if row.get("fps",0)<min_fps: reasons.append("fps_below_threshold")
                if row.get("memoryLevel",0)==2: reasons.append("critical_memory")
            failures+=bool(reasons)
            samples+=1
            fields=("fps","memoryBytes","memoryLevel","memoryAvailableKiB","memorySwapUsedKiB","population",
                    "savedAt","saveErrors","droppedSimSeconds","internalScale","thermalLevel","renderer","healthAgeSeconds")
            handle.write(json.dumps({"elapsedSeconds":round(time.monotonic()-start,2),"failures":reasons,
                                     **{k:row.get(k) for k in fields}})+"\n")
            handle.flush()
            time.sleep(min(interval,max(0,deadline-time.monotonic())))
        passed=samples>0 and failures==0
        handle.write(json.dumps({"summary":True,"passed":passed,"samples":samples,"failedSamples":failures,
                                 "elapsedSeconds":time.monotonic()-start})+"\n")
    return 0 if passed else 1

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--hours",type=float,default=72)
    p.add_argument("--interval",type=float,default=10)
    p.add_argument("--min-fps",type=float,default=20)
    p.add_argument("--output",required=True)
    args=p.parse_args()
    if not 0<args.hours<=168 or not 3<=args.interval<=60 or not 0<args.min_fps<=60:
        p.error("invalid duration, interval or FPS")
    return run(args.hours,args.interval,args.output,args.min_fps)

if __name__=="__main__":
    raise SystemExit(main())
