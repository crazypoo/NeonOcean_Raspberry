"""Compare preregistered fixed-step baseline/candidate logs. Not a release gate."""
import argparse
import hashlib
import json
import math
from pathlib import Path

METRICS=("population","births","deaths","lifeClock","ecologyClock","oxygen","quality","meanHealth","meanSatiety","sixResidual")
CONFIG=("sourceCommit","population","worlds","limit","backend","predation","ticks")

def number(v):
    return type(v) in (int,float) and math.isfinite(v)

def read_plan(path):
    raw=Path(path).read_bytes()
    if len(raw)>16384: raise ValueError("plan size")
    plan=json.loads(raw)
    if not isinstance(plan,dict) or set(plan)!={"version","review","maxAbs","minDecisionReduction"} or plan["version"]!=1:
        raise ValueError("plan shape")
    if not isinstance(plan["review"],str) or not 1<=len(plan["review"].strip())<=200: raise ValueError("review reference required")
    limits=plan["maxAbs"]
    if not isinstance(limits,dict) or set(limits)!=set(METRICS) or any(not number(v) or v<0 for v in limits.values()):
        raise ValueError("explicit metric tolerances required")
    rate=plan["minDecisionReduction"]
    if not number(rate) or not 0<=rate<=1: raise ValueError("decision reduction")
    return plan,hashlib.sha256(raw).hexdigest()

def read_run(path,expected_steering,plan_hash):
    with Path(path).open() as stream:
        h=json.loads(next(stream))
        if h.get("acceptancePlanSha256")!=plan_hash or h.get("steering")!=expected_steering: raise ValueError("plan or cadence mismatch")
        if any(k not in h for k in CONFIG) or h.get("productionCertified") is not False: raise ValueError("run configuration")
        if h["worlds"] not in (2,3) or h["population"] not in (100,200) or type(h["ticks"]) is not int or not 120<=h["ticks"]<=108000 or h["backend"] not in ("native","reference") or type(h["predation"]) is not bool:
            raise ValueError("run bounds")
        rows=[]
        for line in stream:
            if "SCRIPT ERROR" in line or "Parse Error" in line or line.startswith("ERROR:"): raise ValueError("engine error")
            if line.startswith("BACKGROUND_PRESSURE "): rows.append(json.loads(line.removeprefix("BACKGROUND_PRESSURE ")))
    if len(rows)!=1: raise ValueError("missing unique result")
    r=rows[0]
    if r.get("kind")!="isolated_headless_full_ecology" or r.get("passed") is not True or r.get("productionCertified") is not False or r.get("physicalFPS") is not None or r.get("completedBatches")!=h["ticks"] or r.get("requestedTicks")!=h["ticks"] or r.get("openingPopulationPerWorld")!=h["population"] or r.get("steeringInterval")!=expected_steering or r.get("predation") is not h["predation"]:
        raise ValueError("incomplete fixed-step result")
    ticks=list(range(60,h["ticks"]+1,60))
    if ticks[-1]!=h["ticks"]: ticks.append(h["ticks"])
    worlds={}
    for w in r.get("worlds",[]):
        key=w["id"]
        if key in worlds or w.get("completedTicks")!=h["ticks"] or w.get("backend") not in ("gdscript","native-scalar","arm64-neon") or (w["backend"]=="gdscript")!=(h["backend"]=="reference"):
            raise ValueError("world identity/progress")
        if w.get("role")!=("foreground" if key=="world-0" else "background") or w.get("steeringExperiment") is not (expected_steering>0 and key!="world-0"):
            raise ValueError("wrong role/candidate")
        obs=w["observations"]
        if [o.get("tick") for o in obs]!=ticks: raise ValueError("missing observations")
        prior=0
        for o in obs:
            if any(not number(o.get(m)) for m in METRICS) or any(type(o.get(m)) is not int or o[m]<0 for m in ("population","births","deaths","decisions")):
                raise ValueError("invalid observation")
            if o["population"]!=h["population"]+o["births"]-o["deaths"] or not all(0<=o[m]<=100 for m in ("oxygen","quality","meanHealth","meanSatiety")) or o["decisions"]<prior:
                raise ValueError("science invariant")
            prior=o["decisions"]
        if w.get("decisionsTotal")!=prior: raise ValueError("decision count")
        worlds[key]=w
    if set(worlds)!={f"world-{i}" for i in range(h["worlds"])}: raise ValueError("world coverage")
    return h,worlds

def compare(plan_path,baseline,candidate):
    plan,sha=read_plan(plan_path)
    a,base=read_run(baseline,0,sha)
    b,test=read_run(candidate,4,sha)
    if any(a[k]!=b[k] for k in CONFIG): raise ValueError("different run configuration")
    worlds={}
    for key,w in base.items():
        other=test[key]
        diffs={m:max(abs(x[m]-y[m]) for x,y in zip(w["observations"],other["observations"])) for m in METRICS}
        decision=w["decisionsTotal"]
        reduction=(decision-other["decisionsTotal"])/decision if decision else 0.0
        violations=[m for m,v in diffs.items() if v>plan["maxAbs"][m]]
        if key!="world-0" and reduction<plan["minDecisionReduction"]: violations.append("decisionReduction")
        worlds[key]={"maxAbs":diffs,"decisionReduction":reduction,"violations":violations}
    return {"version":1,"acceptancePlanSha256":sha,"configuration":{k:a[k] for k in CONFIG},"worlds":worlds,"withinSubmittedLimits":not any(w["violations"] for w in worlds.values()),"productionCertified":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan",required=True,type=Path)
    p.add_argument("--baseline",required=True,type=Path)
    p.add_argument("--candidate",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    result=compare(a.plan,a.baseline,a.candidate)
    with a.output.open("x") as stream: json.dump(result,stream,indent=2,allow_nan=False)
    if not result["withinSubmittedLimits"]: raise SystemExit("submitted tolerance exceeded")
if __name__=="__main__": main()
