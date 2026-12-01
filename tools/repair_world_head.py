"""Repair a managed world's exact committed head, offline only."""
import argparse
import fcntl
import os
import time
from pathlib import Path
from services.worlds import Worlds
from services.world_store import WorldStore
from services.neonpack import sync_dir

def repair(master,world_id,expected_head):
    master=Path(master).resolve(strict=True)
    if not (master/"worlds-v1.json").is_file():
        raise ValueError("managed world manifest required")
    worlds=Worlds(master)
    # Lock ordering follows the supervisor: master owner, manifest, world.
    with (master/"supervisor.lock").open("a") as owner:
        fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with worlds.locked():
            state=worlds.read()
            if state.get("pending") or (state.get("last") or {}).get("state")=="activating":
                raise ValueError("world transition pending")
            if world_id not in state["worlds"]:
                raise ValueError("unknown or archived world")
            root=worlds.world_root(world_id).resolve(strict=True)
            if not root.is_relative_to(master) or not (root/"world.sqlite3").is_file():
                raise ValueError("world root unavailable")
            with (root/"engine.lock").open("a") as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                store=WorldStore(root)
                try:
                    head=store.db.execute("SELECT MAX(id) FROM snapshots").fetchone()[0]
                    if head!=expected_head: raise ValueError("repair head changed")
                    backup=Path(store.backup(root/"backups"/("before-delta-repair-"+str(time.time_ns())+".sqlite3")))
                    with backup.open("rb") as stream: os.fsync(stream.fileno())
                    sync_dir(backup.parent)
                    sync_dir(root)
                    return {"worldId":world_id,"snapshotId":store.repair_head_payload(expected_head),"backup":str(backup)}
                finally: store.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--master",type=Path,required=True)
    p.add_argument("--world",required=True)
    p.add_argument("--head",type=int,required=True)
    p.add_argument("--confirm-stopped",action="store_true",required=True)
    a=p.parse_args()
    import json
    print(json.dumps(repair(a.master,a.world,a.head)))
if __name__=="__main__": main()
