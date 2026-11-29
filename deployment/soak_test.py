"""Read-only physical hardware soak; no synthetic PASS for missing telemetry."""
import argparse
import json
import math
import re
import time
from pathlib import Path
from .perf_probe import collect

FIELDS=("enginePid","worldInitialized","lifeMode","population","fps","memoryBytes",
        "memoryLevel","memoryAvailableKiB","memorySwapUsedKiB","savedAt","saveErrors",
        "droppedSimSeconds","internalScale","thermalLevel","temperatureTenths",
        "throttled","renderer","healthAgeSeconds","timestamp","ecologyMs","lifeMs","tickMs")

def number(row,key):
    value=row.get(key)
    return value if type(value) in (int,float) and math.isfinite(value) else None

class Monitor:
    def __init__(self,min_fps,max_dropped):
        self.min_fps=min_fps
        self.max_dropped=max_dropped
        self.previous=None
        self.first=None
    def check(self,row):
        if not row: return ["missing_heartbeat"]
        reasons=[]
        for key in ("enginePid","healthAgeSeconds","timestamp","savedAt","saveErrors","droppedSimSeconds",
                    "fps","memoryBytes","memoryLevel","population","thermalLevel","temperatureTenths","throttled"):
            if number(row,key) is None: reasons.append("invalid_"+key)
        if reasons: return reasons
        if row["enginePid"]<=0 or not 0<=row["healthAgeSeconds"]<=8: reasons.append("missing_or_stale_heartbeat")
        if row.get("worldInitialized") is not True: reasons.append("uninitialized_world")
        if row.get("lifeMode") not in ("pet","natural"): reasons.append("inactive_life_mode")
        if not 1<=row["population"]<=100: reasons.append("empty_or_invalid_population")
        if not 0<=row["timestamp"]-row["savedAt"]<=90 or row["savedAt"]<=0: reasons.append("stale_save")
        if row["saveErrors"]!=0: reasons.append("save_errors")
        if row["fps"]<self.min_fps: reasons.append("fps_below_threshold")
        if not 0<=row["memoryLevel"]<2: reasons.append("critical_memory")
        if not 0<=row["thermalLevel"]<2 or not -200<=row["temperatureTenths"]<800: reasons.append("critical_or_unknown_temperature")
        if row["throttled"]<0 or int(row["throttled"])&15: reasons.append("active_power_or_thermal_limit")
        renderer=row.get("renderer")
        if not isinstance(renderer,str) or not renderer.strip() or any(x in renderer.lower() for x in ("llvmpipe","softpipe","swiftshader","dummy")):
            reasons.append("software_or_unknown_renderer")
        if row["droppedSimSeconds"]<0: reasons.append("invalid_simulation_counter")
        if self.first is None: self.first=dict(row)
        if self.previous is not None:
            prev=self.previous
            if row["enginePid"]!=prev["enginePid"]: reasons.append("engine_restarted")
            if row["timestamp"]<=prev["timestamp"]: reasons.append("clock_or_heartbeat_reset")
            if row["savedAt"]<prev["savedAt"]: reasons.append("save_counter_reset")
            if row["droppedSimSeconds"]<prev["droppedSimSeconds"]: reasons.append("simulation_counter_reset")
        if row["droppedSimSeconds"]-self.first["droppedSimSeconds"]>self.max_dropped:
            reasons.append("simulation_drop_budget_exceeded")
        self.previous=dict(row)
        return reasons

def run(hours, interval, output, min_fps, max_dropped=60, build_commit=None, board=None):
    start=time.monotonic()
    deadline=start+hours*3600
    samples=failures=0
    monitor=Monitor(min_fps,max_dropped)
    with Path(output).open("x",encoding="utf-8") as handle:
        handle.write(json.dumps({"schemaVersion":2,"requestedHours":hours,"intervalSeconds":interval,
                                 "minFPS":min_fps,"maxDroppedSeconds":max_dropped,"buildCommit":build_commit,"board":board})+"\n")
        while time.monotonic()<deadline:
            rows=collect()
            row=rows[0] if rows else {}
            reasons=monitor.check(row)
            failures+=bool(reasons)
            samples+=1
            handle.write(json.dumps({"elapsedSeconds":round(time.monotonic()-start,2),"failures":reasons,
                                     **{k:(None if type(row.get(k)) is float and not math.isfinite(row[k]) else row.get(k)) for k in FIELDS}},allow_nan=False)+"\n")
            handle.flush()
            time.sleep(min(interval,max(0,deadline-time.monotonic())))
        elapsed=time.monotonic()-start
        # A short or interrupted run cannot qualify for 72h acceptance.
        passed=samples>=max(1,math.floor(hours*3600/interval)-1) and failures==0 and elapsed>=hours*3600
        handle.write(json.dumps({"summary":True,"passed":passed,"samples":samples,"failedSamples":failures,
                                 "elapsedSeconds":elapsed,"durationQualified":passed and elapsed>=72*3600 and min_fps>=20 and max_dropped<=60 and bool(build_commit and board)})+"\n")
    return 0 if passed else 1

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--hours",type=float,default=72)
    p.add_argument("--interval",type=float,default=10)
    p.add_argument("--min-fps",type=float,default=20)
    p.add_argument("--max-dropped-seconds",type=float,default=60)
    p.add_argument("--output",required=True)
    p.add_argument("--build-commit",help="Exact deployed 40-hex Raspberry source commit")
    p.add_argument("--board",help="Physical board and cooling configuration")
    args=p.parse_args()
    if not 0<args.hours<=168 or not 3<=args.interval<=60 or not 0<args.min_fps<=60 or not 0<=args.max_dropped_seconds<=3600:
        p.error("invalid duration, interval, FPS or drop budget")
    if args.build_commit is not None and not re.fullmatch(r"[0-9a-f]{40}",args.build_commit):
        p.error("invalid build commit")
    if args.board is not None and not 1<=len(args.board.strip())<=200:
        p.error("invalid board description")
    return run(args.hours,args.interval,args.output,args.min_fps,args.max_dropped_seconds,args.build_commit,args.board)

if __name__=="__main__":
    raise SystemExit(main())
