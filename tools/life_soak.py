#!/usr/bin/env python3
"""Real wall-clock lifecycle soak in NEW isolated test storage, never production.

Run from the repository root:
  python3 -m tools.life_soak --output /tmp/neon-life-24h --hours 24 --mode pet --rate 1
  python3 -m tools.life_soak --output /tmp/neon-natural-24h --hours 24 --mode natural --rate 1

Uses the actual supervisor, Godot simulation and SQLite snapshots, without BLE.
The output directory must not exist. Reports are retained on failure.
"""
import argparse
import collections
import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path

from services.neonpack import atomic_json
from services.world_store import WorldStore
from tools import adaptation_soak

ROOT=Path(__file__).resolve().parents[1]
BIOMES={
    "pacific_reef":"pacific","pacific_kelp":"pacific","pacific_deep":"pacific",
    "atlantic_shelf":"atlantic","atlantic_reef":"atlantic","atlantic_deep":"atlantic",
    "indian_reef":"indian","indian_seagrass":"indian","indian_deep":"indian",
    "arctic_ice":"arctic","arctic_shelf":"arctic","arctic_deep":"arctic",
    "southern_ice":"southern","southern_shelf":"southern","southern_open":"southern",
}
def require(ok,message):
    if not ok: raise RuntimeError(message)

def load(world):
    if not (world/"world.sqlite3").is_file(): return None
    store=WorldStore(world,readonly=True)
    try: return store.load()
    finally: store.close()

def live(snapshot):
    return {c["uuid"]:c for c in snapshot["data"]["world"]["creatures"]}

def inspect(previous,current,rate,mode,check_adaptation=False):
    require(current["snapshotId"]==current["headSnapshotId"],"unexpected fallback snapshot")
    data=current["data"];life=data["life"]
    require(life["mode"]==mode and life["time_scale"]==rate,"life policy changed")
    creatures=live(current)
    reserved=sum(int(x["count"]) for x in life["pairs"]+life["broods"])
    require(len(creatures)+reserved<=100,"visible population capacity")
    require(len(life["lineage"])+reserved<=4096,"lineage capacity")
    require(all(0<=c["health"]<=100 for c in creatures.values()),"health range")
    if previous is not None:
        old=previous["data"]["life"];dt=life["clock"]-old["clock"]
        require(current["snapshotId"]>=previous["snapshotId"] and dt>=0,"snapshot or simulation clock regressed")
        for uid,c in live(previous).items():
            if uid not in creatures:
                require(mode!="pet","pet individual unexpectedly disappeared: "+uid)
                continue
            age=creatures[uid]["age_seconds"]-c["age_seconds"]
            require(abs(age-dt*rate)<=max(1e-3,rate*1e-6),"age clock mismatch: "+uid)
            if "companion_seconds" in c and "companion_seconds" in creatures[uid]:
                require(abs(creatures[uid]["companion_seconds"]-c["companion_seconds"]-dt)<=1e-3,"companion clock mismatch")
    sample={"snapshot":current["snapshotId"],"lifeClock":life["clock"],"population":len(creatures),
            "births":life["births"],"deaths":life["deaths"],"oxygen":data["ecology"]["oxygen"],
            "quality":data["ecology"]["quality"]}
    if check_adaptation:
        sample["adaptation"]=adaptation_soak.inspect(previous,current)
    return sample

def run(args):
    output=Path(args.output).absolute()
    output.mkdir(mode=0o700,parents=False,exist_ok=False)
    world=output/"world";world.mkdir()
    # Drop inherited production paths, IPC tokens and software launcher flags.
    env={k:v for k,v in os.environ.items() if not k.startswith("NEONOCEAN_")}
    for key in ("XDG_DATA_HOME","XDG_CONFIG_HOME","XDG_CACHE_HOME","XDG_RUNTIME_DIR"):
        directory=output/key.lower();directory.mkdir(mode=0o700);env[key]=str(directory)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    env.update(NEONOCEAN_WORLD_ROOT=str(world),NEONOCEAN_OFFLINE_LIFE="0",
               NEONOCEAN_IPC_PORT=str(port),NEONOCEAN_PYTHON=sys.executable,GODOT_BIN=args.godot)
    atomic_json(world/"bootstrap-request.json",{"schemaVersion":1,"requestId":str(uuid.uuid4()),
        "modeRevision":0,"lifetimeRevision":0,"config":{"catalogVersion":1,"oceanId":BIOMES[args.biome],
        "biomeId":args.biome,"mode":args.mode,"timeScale":args.rate,"acceptProvisional":True}})
    process=None;previous=None;initial=None;records=0;restarts=0;report={"status":"FAIL"}
    start=time.monotonic();end=start+args.hours*3600
    next_restart=start+args.restart_hours*3600
    def launch(log):
        return subprocess.Popen([sys.executable,"-m","deployment.supervisor","--headless"],
            cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    def stop(p):
        if p.poll() is None:
            p.send_signal(signal.SIGTERM)
            try: p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid,signal.SIGKILL);p.wait()
                raise RuntimeError("supervisor graceful shutdown timed out")
        require(p.returncode==0,"supervisor exited "+str(p.returncode))
    def opening_guard(current):
        if args.mode!="natural" or args.rate!=1 or initial is None: return
        if current["data"]["life"]["clock"]-initial["data"]["life"]["clock"]>3600: return
        long_lived={uid for uid,row in initial["data"]["world"].get("lifeSummaries",{}).items() if row["remainingLow"]>86400*7}
        if not long_lived: return
        lineage=current["data"]["life"]["lineage"]
        losses=[uid for uid in long_lived if uid not in live(current) and lineage.get(uid,{}).get("death_cause") not in ("age","predation","combat")]
        require(len(losses)<=max(1,int(len(long_lived)*.2)),"opening non-predation mortality exceeds 20%")
    try:
        with (output/"engine.log").open("w") as log,(output/"samples.jsonl").open("w") as samples:
            process=launch(log)
            while time.monotonic()<end:
                require(process.poll() is None,"supervisor exited unexpectedly")
                try: current=load(world)
                except sqlite3.OperationalError: current=None
                if current:
                    sample=inspect(previous,current,args.rate,args.mode,args.adaptation)
                    if initial is None: initial=current
                    opening_guard(current)
                    if previous is None or current["snapshotId"]!=previous["snapshotId"]:
                        samples.write(json.dumps(sample)+"\n");samples.flush();records+=1
                    previous=current
                elif time.monotonic()-start>90:
                    raise RuntimeError("no valid saved world within startup window")
                if args.restart_hours>0 and time.monotonic()>=next_restart and previous is not None:
                    stop(process)
                    saved=load(world);inspect(previous,saved,args.rate,args.mode,args.adaptation)
                    previous=saved
                    process=launch(log);restarts+=1
                    next_restart=time.monotonic()+args.restart_hours*3600
                time.sleep(min(args.interval,max(0,end-time.monotonic())))
            stop(process);process=None
            final=load(world)
            require(initial is not None and final is not None,"missing soak snapshots")
            last=inspect(previous,final,args.rate,args.mode,args.adaptation)
            require(final["data"]["life"]["clock"]>initial["data"]["life"]["clock"],"simulation did not progress")
            if args.restart_hours>0 and args.restart_hours<args.hours:
                require(restarts>0,"planned restart not exercised")
            log.flush()
            with (output/"engine.log").open(errors="replace") as reader:
                require(not any("SCRIPT ERROR" in line or "Parse Error" in line or line.startswith("ERROR:") for line in reader),"engine errors in log")
            generation_receipt=adaptation_soak.multigeneration_receipt(initial,final) if args.adaptation_multigeneration else None
            report={"status":"PASS","wallSeconds":time.monotonic()-start,"mode":args.mode,"rate":args.rate,
                    "biome":args.biome,"samples":records,"restarts":restarts,"last":last,"adaptationChecks":args.adaptation,"multigenerationReceipt":generation_receipt,
                    "scope":"headless actual supervisor and SQLite; not display/BLE or physical power-loss test"}
    except BaseException as error:
        report["error"]=str(error)
        raise
    finally:
        try:
            if process is not None and process.poll() is None: stop(process)
        finally: atomic_json(output/"report.json",report)
    print(json.dumps(report,indent=2))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True)
    p.add_argument("--godot",default=os.environ.get("GODOT_BIN","godot"))
    p.add_argument("--hours",type=float,default=24)
    p.add_argument("--restart-hours",type=float,default=12)
    p.add_argument("--interval",type=float,default=15)
    p.add_argument("--mode",choices=("pet","natural"),default="pet")
    p.add_argument("--rate",type=int,choices=(1,30,365),default=1)
    p.add_argument("--biome",choices=sorted(BIOMES),default="pacific_reef")
    p.add_argument("--adaptation",action="store_true",help="require actual exact genetics and six-pool snapshot receipts in natural mode")
    p.add_argument("--adaptation-multigeneration",action="store_true",help="require actual retained G2-or-later births and deaths within the isolated run")
    args=p.parse_args()
    if args.adaptation_multigeneration:
        args.adaptation=True
    if not 0.05<=args.hours<=168 or not 0<=args.restart_hours<=168 or not 1<=args.interval<=60:
        p.error("invalid duration or interval")
    if args.adaptation and args.mode!="natural":
        p.error("--adaptation requires --mode natural")
    run(args)

if __name__=="__main__":
    main()
