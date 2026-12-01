"""Disposable source archive, never patches the production capacity contract."""
import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path
from tools.scale_isolated_world import patch_limits

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--godot",type=Path,required=True)
    p.add_argument("--population",type=int,choices=(100,200),default=200)
    p.add_argument("--worlds",type=int,choices=(2,3),default=2)
    p.add_argument("--ticks",type=int,default=3600)
    p.add_argument("--science-days",type=int,choices=(7,30))
    p.add_argument("--steering",type=int,choices=(0,4),default=0)
    p.add_argument("--no-predation",action="store_true")
    p.add_argument("--backend",choices=("reference","native"),default="reference")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--acceptance-plan",type=Path)
    a=p.parse_args()
    if not 120<=a.ticks<=108000: p.error("tick range")
    if a.science_days and a.acceptance_plan: p.error("acceptance plan requires fixed-step run")
    plan_hash=None
    if a.acceptance_plan:
        from tools.background_steering_gate import read_plan
        _,plan_hash=read_plan(a.acceptance_plan)
    if a.science_days and (a.steering or a.no_predation): p.error("steering experiment requires full fixed-step run")
    godot=a.godot.resolve(strict=True)
    repo=Path(__file__).resolve().parents[1]
    sha=subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"],text=True).strip()
    with a.output.open("x") as log,tempfile.TemporaryDirectory(prefix="neon-background-") as d:
        root=Path(d)/"source";root.mkdir()
        archive=Path(d)/"source.tar"
        with archive.open("wb") as stream: subprocess.run(["git","-C",str(repo),"archive",sha],stdout=stream,check=True)
        subprocess.run(["tar","-xf",str(archive),"-C",str(root)],check=True)
        limit=patch_limits(root,a.population)
        import shutil
        shutil.rmtree(root/"godot/native",ignore_errors=True)
        env={k:v for k,v in os.environ.items() if not k.startswith("NEONOCEAN_")}
        env.update({"NEONOCEAN_NATIVE":"1" if a.backend=="native" else "0","NEONOCEAN_REQUIRE_NATIVE":"1" if a.backend=="native" else "0","XDG_DATA_HOME":str(Path(d)/"data"),"XDG_CONFIG_HOME":str(Path(d)/"config"),"XDG_CACHE_HOME":str(Path(d)/"cache")})
        log.write(json.dumps({"sourceCommit":sha,"population":a.population,"worlds":a.worlds,"limit":limit,"backend":a.backend,"steering":a.steering,"predation":not a.no_predation,"ticks":a.ticks,"acceptancePlanSha256":plan_hash,"productionCertified":False})+"\n");log.flush()
        if a.backend=="native": subprocess.run(["bash","deployment/build_native.sh"],cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
        cmd=[str(godot),"--headless","--path",str(root/"godot"),"--script","res://tests/background_pressure.gd","--",f"--population={a.population}",f"--worlds={a.worlds}",f"--ticks={a.ticks}"]
        if a.science_days: cmd.append(f"--science-days={a.science_days}")
        cmd.append(f"--steering={a.steering}")
        if a.no_predation: cmd.append("--no-predation")
        subprocess.run(cmd,cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
    text=a.output.read_text()
    if a.science_days:
        rows=[json.loads(x.removeprefix("BACKGROUND_SCIENCE ")) for x in text.splitlines() if x.startswith("BACKGROUND_SCIENCE ")]
        hourly=[json.loads(x.removeprefix("BACKGROUND_SCIENCE_HOUR ")) for x in text.splitlines() if x.startswith("BACKGROUND_SCIENCE_HOUR ")]
        if len(rows)!=1 or rows[0].get("passed") is not True or rows[0].get("completedHours")!=a.science_days*24 or rows[0].get("openingPopulationPerWorld")!=a.population or rows[0].get("worldCount")!=a.worlds or rows[0].get("fullMotionTicks") is not False or len(hourly)!=a.science_days*24 or any(h.get("hour")!=i+1 or len(h.get("worlds",[]))!=a.worlds or any((w.get("backend")=="gdscript")!=(a.backend=="reference") for w in h["worlds"]) for i,h in enumerate(hourly)) or any(x in text for x in ("SCRIPT ERROR","Parse Error","\nERROR:")):
            raise SystemExit("incomplete reduced-cadence science evidence")
        print(json.dumps(rows[0],sort_keys=True))
        return
    rows=[json.loads(x.removeprefix("BACKGROUND_PRESSURE ")) for x in text.splitlines() if x.startswith("BACKGROUND_PRESSURE ")]
    if len(rows)!=1 or rows[0].get("passed") is not True or rows[0].get("completedBatches")!=a.ticks or rows[0].get("openingPopulationPerWorld")!=a.population or len(rows[0].get("worlds",[]))!=a.worlds or any(w.get("completedTicks")!=a.ticks or (w.get("backend")=="gdscript")!=(a.backend=="reference") for w in rows[0]["worlds"]) or any(x in text for x in ("SCRIPT ERROR","Parse Error","\nERROR:")):
        raise SystemExit("incomplete background evidence")
    if rows[0].get("steeringInterval")!=a.steering or rows[0].get("predation") is not (not a.no_predation): raise SystemExit("steering configuration mismatch")
    expected=list(range(60,a.ticks+1,60))
    if expected[-1]!=a.ticks: expected.append(a.ticks)
    for w in rows[0]["worlds"]:
        if [r.get("tick") for r in w.get("observations",[])]!=expected or w.get("decisionsTotal")!=w["observations"][-1].get("decisions") or w.get("steeringExperiment") is not (a.steering>0 and w.get("role")=="background"):
            raise SystemExit("incomplete fixed-step steering evidence")
    print(json.dumps(rows[0],sort_keys=True))
if __name__=="__main__": main()
