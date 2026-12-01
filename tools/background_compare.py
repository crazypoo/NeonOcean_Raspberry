"""Compare actual reduced-cadence Native/Reference evidence; never certify release."""
import argparse
import json
import math
import re
from pathlib import Path

METRICS=("population","births","deaths","lifeClock","oxygen","quality","fiveResidual","sixResidual")
PREFIX="BACKGROUND_SCIENCE_HOUR "
FINAL="BACKGROUND_SCIENCE "

def finite(value):
    return type(value) in (int,float) and math.isfinite(value)

def read(path,backend):
    header=None
    final=None
    hours=[]
    with Path(path).open() as stream:
        for line in stream:
            if header is None:
                header=json.loads(line)
                if not re.fullmatch("[0-9a-f]{40}",header.get("sourceCommit","")) or header.get("backend")!=backend:
                    raise ValueError("source/backend")
                continue
            if "SCRIPT ERROR" in line or "Parse Error" in line or line.startswith("ERROR:"):
                raise ValueError("engine error")
            if line.startswith(PREFIX):
                row=json.loads(line[len(PREFIX):])
                if final is not None or row.get("hour")!=len(hours)+1 or len(hours)>=720: raise ValueError("hour sequence")
                worlds=row.get("worlds")
                if not isinstance(worlds,list) or len(worlds)!=header.get("worlds"): raise ValueError("world count")
                ids={}
                for world in worlds:
                    key=world.get("id")
                    if not isinstance(key,str) or key in ids or any(not finite(world.get(m)) for m in METRICS):
                        raise ValueError("world metrics")
                    if (world.get("backend")=="gdscript")!=(backend=="reference") or not isinstance(world.get("backend"),str) or not world["backend"]:
                        raise ValueError("backend evidence")
                    if not 0<=world["oxygen"]<=100 or not 0<=world["quality"]<=100 or world["population"]<=0 or world["births"]<0 or world["deaths"]<0 or world["lifeClock"]<0 or world["population"]!=header.get("population",0)+world["births"]-world["deaths"]:
                        raise ValueError("science invariant")
                    ids[key]=world
                hours.append(ids)
            elif line.startswith(FINAL):
                if final is not None: raise ValueError("duplicate final")
                final=json.loads(line[len(FINAL):])
    if header is None or final is None or final.get("passed") is not True or final.get("fullMotionTicks") is not False or final.get("productionCertified") is not False:
        raise ValueError("missing reduced-cadence completion")
    days=final.get("requestedDays")
    if days not in (7,30) or len(hours)!=days*24 or final.get("completedHours")!=len(hours) or final.get("worldCount")!=header.get("worlds") or final.get("openingPopulationPerWorld")!=header.get("population"):
        raise ValueError("incomplete coverage")
    expected={f"world-{i}" for i in range(header["worlds"])}
    if any(set(h)!=expected for h in hours): raise ValueError("world identity")
    return header,days,hours

def compare(reference,native):
    a,days,ref=read(reference,"reference")
    b,native_days,nat=read(native,"native")
    if days!=native_days or any(a.get(k)!=b.get(k) for k in ("sourceCommit","population","worlds","limit")):
        raise ValueError("different run configuration")
    result={}
    for key in sorted(ref[0]):
        values={}
        for metric in METRICS:
            diffs=[abs(x[key][metric]-y[key][metric]) for x,y in zip(ref,nat)]
            values[metric]={"maxAbs":max(diffs),"meanAbs":sum(diffs)/len(diffs),"finalAbs":diffs[-1],"firstNonzeroHour":next((i+1 for i,d in enumerate(diffs) if d>0),None)}
        result[key]=values
    return {"version":1,"sourceCommit":a["sourceCommit"],"populationPerWorld":a["population"],"worldCount":a["worlds"],"days":days,"hoursCompared":len(ref),"metrics":result,"equivalence":"not_certified","productionCertified":False,"model":"reduced_cadence_science","note":"Independent cryptographic UUIDs and reduced cadence may alter behavior. Thresholds require scientific review; no exact trajectory or physical performance claim."}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference",type=Path,required=True)
    p.add_argument("--native",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    result=compare(a.reference,a.native)
    with a.output.open("x") as stream: json.dump(result,stream,indent=2,allow_nan=False)
    print("BACKGROUND comparison report generated; equivalence NOT certified.")
if __name__=="__main__": main()
