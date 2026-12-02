"""Local explicit release pointer switch. Operator must trust the checkout."""
import argparse
import fcntl
import os
import subprocess
import json
import sys
from pathlib import Path
from services.world_store import WorldStore
from deployment.software_release import cognition_renderer_preflight
import time

def cognition_preflight(dest, head, godot="godot"):
    """Fail closed on an unverified cognition reader before pointer change.

    The destination is an explicitly trusted checkout. Check the full
    candidate headless restore as well as its wire contract.
    """
    if not head:
        return
    if head["snapshotId"] != head["headSnapshotId"]:
        raise ValueError("release switch requires an exact valid head")
    data=head["data"]
    section=data.get("cognition")
    if section is None and not any("orca_population_model" in c for c in data.get("world",{}).get("creatures",[]) if isinstance(c,dict)):
        return
    if not (dest/"services/cognition_contract.py").is_file():
        raise ValueError("destination lacks cognition wire validator")
    payload=json.dumps({"cognition":section,"world":data["world"],"ecology":data["ecology"]},allow_nan=False)
    code=("import json,sys;sys.path.insert(0,sys.argv[1]);"
          "from services.cognition_contract import validate;"
          "d=json.load(sys.stdin);validate(d['cognition'],d['world'],d['ecology'])")
    try:
        subprocess.run([sys.executable,"-I","-c",code,str(dest)],input=payload,
                       check=True,timeout=30,capture_output=True,text=True)
    except (subprocess.SubprocessError,OSError) as exc:
        raise ValueError("destination rejects cognition wire schema") from exc
    cognition_renderer_preflight(dest,json.dumps(data,allow_nan=False).encode("utf-8"),{**os.environ,"GODOT_BIN":godot})

def switch(root,world,target=None,rollback=False,godot="godot"):
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    world=Path(world)
    world.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (world/"engine.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        from services.shared_world_fence import require_startable
        require_startable(world)
        current=root/"current"
        previous=root/"previous"
        dest=previous.resolve(strict=True) if rollback else Path(target).resolve(strict=True)
        if not (dest/"godot/project.godot").is_file() or not (dest/"deployment/supervisor.py").is_file():
            raise ValueError("not a release checkout")
        env=os.environ.copy()
        for key in ("NEONOCEAN_WORLD_ROOT","NEONOCEAN_OTA_ROOT","NEONOCEAN_SCENE_ROOT","NEONOCEAN_RUNTIME_DIR","NEONOCEAN_IPC_TOKEN"):
            env.pop(key,None)
        smoke=subprocess.run([godot,"--headless","--path",str(dest/"godot"),"--quit-after","30"],env=env,check=True,timeout=60,capture_output=True,text=True)
        if any(marker in smoke.stdout+smoke.stderr for marker in ("SCRIPT ERROR","Parse Error","ERROR:")):
            raise ValueError("release smoke test emitted an engine error")
        if (world/"world.sqlite3").exists():
            store=WorldStore(world)
            try:
                cognition_preflight(dest,store.load(),godot)
                store.backup(world/("before-release-"+str(time.time_ns())+".sqlite3"))
            finally:
                store.close()
        old=current.resolve(strict=True) if current.is_symlink() else None
        if current.exists() and not current.is_symlink():
            raise ValueError("current must be a symlink")
        def point(link,dest):
            tmp=link.with_name(link.name+".tmp")
            tmp.unlink(missing_ok=True)
            tmp.symlink_to(dest,target_is_directory=True)
            os.replace(tmp,link)
        if old is not None:
            point(previous,old)
        point(current,dest)
        return str(dest)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",default=str(Path.home()/".local/share/neonocean-release"))
    p.add_argument("--world",default=str(Path.home()/".local/share/neonocean/world"))
    p.add_argument("--godot",default="godot")
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--checkout")
    group.add_argument("--rollback",action="store_true")
    p.add_argument("--confirm-stopped",required=True,action="store_true")
    p.add_argument("--confirm-trusted",required=True,action="store_true")
    a=p.parse_args()
    print(switch(a.root,a.world,a.checkout,a.rollback,a.godot))
if __name__=="__main__":
    main()
