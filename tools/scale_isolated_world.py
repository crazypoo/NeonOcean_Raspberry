"""Run experimental expanded full-world stress in a disposable git archive.
Never edit a checkout or load a user's world; never install a generated module.
"""
import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

LIMIT_FILES={
    "godot/core/capacity_contract.gd":"const RELEASE_RESIDENTS:=100",
    "native/capacity_limits.h":"constexpr int release_residents=100;",
    "services/capacity_contract.py":"RELEASE_RESIDENTS = 100",
}
def patch_limits(root, population):
    if population not in (100,200,300,500,1000):
        raise ValueError("unsupported population")
    limit=min(1000,population+20)
    for name,old in LIMIT_FILES.items():
        path=root/name
        text=path.read_text()
        if text.count(old)!=1:
            raise ValueError("unexpected release gate: "+name)
        path.write_text(text.replace(old,old.replace("100",str(limit))))
    return limit

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--godot",type=Path,required=True)
    p.add_argument("--population",type=int,choices=(100,200,300,500,1000),required=True)
    p.add_argument("--backend",choices=("reference","native"),default="reference")
    p.add_argument("--ticks",type=int,default=3600)
    p.add_argument("--science-days",type=int,choices=(7,30))
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if not 120<=a.ticks<=108000: p.error("tick range")
    godot=a.godot.resolve(strict=True)
    repo=Path(__file__).resolve().parents[1]
    revision=subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"],text=True).strip()
    with a.output.open("x") as output, tempfile.TemporaryDirectory(prefix="neon-scale-isolated-") as d:
        root=Path(d)/"source";root.mkdir()
        # The archive contains committed source only, no installed world data.
        archive=Path(d)/"source.tar"
        with archive.open("wb") as dest:
            subprocess.run(["git","-C",str(repo),"archive",revision],stdout=dest,check=True)
        subprocess.run(["tar","-xf",str(archive),"-C",str(root)],check=True)
        limit=patch_limits(root,a.population)
        import shutil
        shutil.rmtree(root/"godot/native",ignore_errors=True)
        env={k:v for k,v in os.environ.items() if not k.startswith("NEONOCEAN_")}
        env.update({"NEONOCEAN_NATIVE":"1" if a.backend=="native" else "0","NEONOCEAN_REQUIRE_NATIVE":"1" if a.backend=="native" else "0","XDG_DATA_HOME":str(Path(d)/"data"),"XDG_CONFIG_HOME":str(Path(d)/"config"),"XDG_CACHE_HOME":str(Path(d)/"cache")})
        output.write(json.dumps({"kind":"isolated_header","revision":revision,"population":a.population,"limit":limit,"backend":a.backend,"releaseCertified":False})+"\n")
        output.flush()
        if a.backend=="native":
            subprocess.run(["bash","deployment/build_native.sh"],cwd=root,env=env,stdout=output,stderr=subprocess.STDOUT,check=True)
        cmd=[str(godot),"--headless","--path",str(root/"godot"),"--script","res://tests/scale_world_pressure.gd","--",f"--population={a.population}",f"--ticks={a.ticks}"]
        if a.backend=="native": cmd.append("--native")
        if a.science_days:
            cmd=[str(godot),"--headless","--path",str(root/"godot"),"--script","res://tests/ecology_resilience_soak.gd","--","--scenario=normal",f"--days={a.science_days}",f"--scale-population={a.population}"]
        subprocess.run(cmd,cwd=root,env=env,stdout=output,stderr=subprocess.STDOUT,check=True)
    text=a.output.read_text()
    if a.science_days:
        rows=[]
        for line in text.splitlines():
            if line.startswith("{"):
                row=json.loads(line)
                if "completedHours" in row: rows.append(row)
        if len(rows)!=1 or rows[0].get("scalePopulation")!=a.population or rows[0].get("completedHours")!=a.science_days*24 or rows[0].get("firstFailedSixPoolHour")!=-1 or (rows[0].get("backend")=="gdscript")!=(a.backend=="reference") or "ecology resilience invariants: PASS" not in text or any(x in text for x in ("SCRIPT ERROR","Parse Error","\nERROR:")):
            raise SystemExit("incomplete or failed scientific evidence")
        print(json.dumps(dict(rows[0],releaseCertified=False),sort_keys=True))
        return
    rows=[json.loads(line.removeprefix("SCALE_WORLD_PRESSURE ")) for line in text.splitlines() if line.startswith("SCALE_WORLD_PRESSURE ")]
    if len(rows)!=1 or rows[0].get("passed") is not True or rows[0].get("population")!=a.population or rows[0].get("completedTicks")!=a.ticks or any(x in text for x in ("SCRIPT ERROR","Parse Error","\nERROR:")):
        raise SystemExit("incomplete or failed runtime evidence")
    print(json.dumps(rows[0],sort_keys=True))
if __name__=="__main__":
    main()
