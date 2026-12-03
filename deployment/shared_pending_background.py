"""Bounded nonaffected background simulation during a disposable terminal wait.

Reuse the existing BackgroundAdmission cap, memory/disk policy and per-world
engine locks. Never advance the active quarantined world or change its epoch.
"""
import json
import os
import subprocess
import tempfile
from pathlib import Path
from .background_admission import BackgroundAdmission
from services.neonpack import atomic_json
from services.shared_world_fence import require_startable

REPO=Path(__file__).resolve().parents[1]

def run_chunk(worlds,active,env,*,seconds=10):
    if env.get("NEONOCEAN_SHARED_PENDING_BACKGROUND")!="1": return None
    if type(seconds) is not int or not 1<=seconds<=15: raise ValueError("pending background budget")
    if worlds.context()["worldId"]!=active or worlds.transitioning(): return None
    child_env=dict(env)
    base=Path(env.get("XDG_DATA_HOME",Path.home()/".local/share"))/"neonocean"
    child_env.setdefault("NEONOCEAN_OTA_ROOT",str(base/"ota"))
    with tempfile.TemporaryDirectory(prefix="neon-pending-background-") as tmp:
        admission=BackgroundAdmission(worlds,active,child_env,tmp)
        try:
            admission.acquire()
            if not admission.roots: return None
            key,roots=next(iter(admission.roots.items()))
            if key==active or worlds.context()["worldId"]!=active or worlds.transitioning():
                raise ValueError("pending background scope")
            require_startable(roots["world"])
            head=admission.opening[key]
            plan=Path(tmp)/"plan.json"
            atomic_json(plan,{"id":key,"roots":roots,"seconds":seconds,"head":head})
            # No phone/OTA/control environment or session token. Inherit the
            # selected engine lock descriptor so a parent crash cannot
            # release ownership while Godot is still running.
            allowed={"PATH","HOME","USER","LOGNAME","LANG","LC_ALL","TZ","NEONOCEAN_NATIVE","NEONOCEAN_BACKGROUND_STEERING_EXPERIMENT"}
            process_env={k:v for k,v in env.items() if k in allowed or k.startswith("LC_")}
            process_env["NEONOCEAN_PENDING_BACKGROUND_PLAN"]=str(plan)
            result=subprocess.run([env.get("GODOT_BIN","godot"),"--headless","--path",str(REPO/"godot"),
                "--script","res://core/shared_pending_background.gd"],env=process_env,cwd=REPO,
                pass_fds=(admission.locks[key].fileno(),),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                text=True,timeout=seconds+40)
            prefix="SHARED_PENDING_BACKGROUND="
            rows=[json.loads(s[len(prefix):]) for s in result.stdout.splitlines() if s.startswith(prefix)]
            if result.returncode or "SCRIPT ERROR" in result.stdout or "ERROR:" in result.stdout or len(rows)!=1:
                raise ValueError("pending background engine failed")
            row=rows[0];snap=worlds.snapshot(key)
            if row.get("id")!=key or type(row.get("ticks")) not in (int,float) or row["ticks"]<=0 or not snap or snap["snapshotId"]!=snap["headSnapshotId"] or snap["snapshotId"]!=row.get("head") or snap["snapshotId"]<=head:
                raise ValueError("pending background durable receipt")
            return row
        finally: admission.close()
