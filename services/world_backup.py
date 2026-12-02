"""Offline coordinated world-set export and recovery to a NEW master root.

Stop the supervisor and every engine. Never overlay an existing master root.
This is world data only, not a backup of device binding, trust or OTA resources.
"""
import argparse
import fcntl
import os
import shutil
import sqlite3
import tempfile
from contextlib import ExitStack, closing
from pathlib import Path
from .worlds import Worlds
from .neonpack import atomic_json, strict_json, sync_dir
from deployment.software_release import backup_world, file_digest

INDEX="worldset-backup.json"
MANIFEST="worlds-v1.json"
POLICIES=("mode.json","lifetime.json","ecology.json","combat.json","balance-policy.json")

def require(ok,message):
    if not ok: raise ValueError(message)

def settled(worlds):
    state=worlds.read()
    require(not state["pending"] and not (state["last"] and state["last"]["state"]=="activating"),"world transition pending")
    return state

def allowed_paths(worlds,state):
    out={MANIFEST,"legacy-settings/scenes/scenes.json","resource-references.json"}
    out.update("legacy-settings/ecology/"+name for name in POLICIES)
    for uid in {**state["worlds"],**state.get("archived",{})}:
        root=worlds.world_root(uid)
        rel=root.relative_to(worlds.root)
        out.add(str(rel/"world.sqlite3"))
        out.add(str(rel/"bootstrap-request.json"))
        if uid!="legacy":
            parent=rel.parent
            out.add(str(parent/"scenes"/"scenes.json"))
            out.update(str(parent/"ecology"/p) for p in POLICIES)
    return out

def validate_worlds(root):
    worlds=Worlds(root)
    state=settled(worlds)
    live=set()
    for uid in {**state["worlds"],**state.get("archived",{})}:
        from .shared_world_fence import require_unsealed
        require_unsealed(worlds.world_root(uid))
        path=worlds.world_root(uid)/"world.sqlite3"
        if not path.exists():
            # An uninitialized legacy installation or an explicitly failed
            # creation may have no database. Never silently lose a settled world.
            last=state.get("last") or {}
            require((uid=="legacy" and len(state["worlds"])==1) or
                    (last.get("state")=="failed" and last.get("to")==uid and uid!=state["active"]) or
                    state.get("archived",{}).get(uid,{}).get("archiveIncomplete") is True,
                    "settled world database missing")
            continue
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            require(db.execute("PRAGMA quick_check").fetchone()==("ok",),"database integrity")
            from .shared_world_fence import require_unreserved
            require_unreserved(db)
        snap=worlds.snapshot(uid)
        if not snap:
            last=state.get("last") or {}
            require((uid=="legacy" and len(state["worlds"])==1) or
                    (last.get("state")=="failed" and last.get("to")==uid and uid!=state["active"]) or
                    state.get("archived",{}).get(uid,{}).get("archiveIncomplete") is True,
                    "settled world snapshot missing")
            continue
        require(snap.get("headSnapshotId",snap["snapshotId"])==snap["snapshotId"],"latest world snapshot invalid")
        for creature in snap["data"]["world"]["creatures"]:
            uid=creature["uuid"]
            require(uid not in live,"duplicate live individual across worlds")
            live.add(uid)
    return state

def copy_file(src,dst):
    require(src.is_file() and not src.is_symlink(),"unsafe source file")
    dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(src,dst)
    os.chmod(dst,0o600)
    with dst.open("rb") as f: os.fsync(f.fileno())

def publish(stage,dest):
    require(not dest.exists() and not dest.is_symlink(),"destination already exists")
    for folder,_,_ in os.walk(stage,topdown=False): sync_dir(folder)
    os.rename(stage,dest)
    sync_dir(dest.parent)

def locations(source,destination):
    source=Path(source).resolve(strict=True)
    destination=Path(destination).absolute()
    require(source.is_dir() and destination.parent.is_dir() and not destination.exists() and not destination.is_symlink(),"new destination directory required")
    destination=destination.parent.resolve()/destination.name
    require(not destination.is_relative_to(source) and not source.is_relative_to(destination),"source and destination must be separate")
    return source,destination

def export(source,destination,legacy_scene_root=None,legacy_ecology_root=None,ota_root=None):
    root,dest=locations(source,destination)
    # Default layout beside the master; custom deployments can pass explicit roots.
    legacy_scene_root=legacy_scene_root or os.getenv("NEONOCEAN_SCENE_ROOT") or root.parent/"scenes"
    legacy_ecology_root=legacy_ecology_root or os.getenv("NEONOCEAN_ECOLOGY_ROOT") or root.parent/"ecology"
    ota_root=ota_root or os.getenv("NEONOCEAN_OTA_ROOT") or root.parent/"ota"
    worlds=Worlds(root)
    with ExitStack() as stack:
        supervisor=stack.enter_context((root/"supervisor.lock").open("a"))
        fcntl.flock(supervisor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stack.enter_context(worlds.locked())
        state=settled(worlds)
        for uid in sorted(set(state["worlds"])|set(state.get("archived",{}))):
            world=worlds.world_root(uid)
            require(world.is_dir() and world.resolve().is_relative_to(root),"world root missing")
            lock=stack.enter_context((world/"engine.lock").open("a"))
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        estimate=sum((root/name).stat().st_size for name in allowed_paths(worlds,state) if (root/name).is_file())
        for uid in {**state["worlds"],**state.get("archived",{})}:
            wal=worlds.world_root(uid)/"world.sqlite3-wal"
            if wal.is_file(): estimate+=wal.stat().st_size
        for folder,names in ((legacy_scene_root,("scenes.json",)),(legacy_ecology_root,POLICIES),(ota_root,("registry.json",))):
            for name in names:
                p=Path(folder)/name
                if p.is_file(): estimate+=p.stat().st_size
        require(shutil.disk_usage(dest.parent).free>estimate*2+64*1024*1024,"backup disk capacity")
        with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".worldset-") as tmp:
            stage=Path(tmp)/"data"
            stage.mkdir(mode=0o700)
            atomic_json(stage/MANIFEST,state)
            for uid in {**state["worlds"],**state.get("archived",{})}:
                world=worlds.world_root(uid)
                target=stage/world.relative_to(root)
                target.mkdir(parents=True,exist_ok=True)
                if backup_world(world,target/"world.sqlite3"):
                    os.chmod(target/"world.sqlite3",0o600)
            for name in sorted(allowed_paths(worlds,state)-{MANIFEST}):
                src=root/name
                if src.name=="world.sqlite3" or not src.exists(): continue
                require(src.resolve().is_relative_to(root) and src.stat().st_size<=1024*1024,"unsafe policy or bootstrap file")
                copy_file(src,stage/name)
            # Explicit optional external roots are copied as data, never as trust.
            extras={}
            if legacy_scene_root: extras["legacy-settings/scenes/scenes.json"]=Path(legacy_scene_root)/"scenes.json"
            if legacy_ecology_root:
                extras.update({"legacy-settings/ecology/"+name:Path(legacy_ecology_root)/name for name in POLICIES})
            if ota_root: extras["resource-references.json"]=Path(ota_root)/"registry.json"
            for name,src in extras.items():
                if src.exists():
                    require(src.stat().st_size<=16*1024*1024,"external metadata too large")
                    copy_file(src,stage/name)
            validate_worlds(stage)
            # Check the source as well: an invalid existing DB must not be
            # interpreted as an intentionally empty world.
            validate_worlds(root)
            records={name:file_digest(stage/name) for name in sorted(allowed_paths(worlds,state)) if (stage/name).is_file()}
            atomic_json(stage/INDEX,{"schemaVersion":1,"files":records})
            publish(stage,dest)
    return {"state":"exported","worlds":len(state["worlds"]),"path":str(dest)}

def recover(source,destination):
    root,dest=locations(source,destination)
    index=root/INDEX
    require(index.is_file() and not index.is_symlink() and index.stat().st_size<=98304,"backup index missing")
    raw=strict_json(index.read_bytes())
    require(isinstance(raw,dict) and raw.get("schemaVersion")==1 and isinstance(raw.get("files"),dict),"backup index invalid")
    records=raw["files"]
    require(MANIFEST in records and len(records)<=300,"backup file count")
    # Validate the manifest before constructing any path from the index.
    manifest=root/MANIFEST
    require(manifest.is_file() and not manifest.is_symlink() and manifest.stat().st_size<=32768 and file_digest(manifest)==records[MANIFEST],"manifest digest mismatch")
    worlds=Worlds(root)
    state=settled(worlds)
    allowed=allowed_paths(worlds,state)
    require(set(records)<=allowed,"unexpected backup path")
    # Reject an omitted file even if its bytes still exist in the backup.
    require(set(records)=={name for name in allowed if (root/name).is_file()},"backup index inventory mismatch")
    estimate=sum((root/name).stat().st_size for name in records if (root/name).is_file())
    require(shutil.disk_usage(dest.parent).free>estimate+64*1024*1024,"recovery disk capacity")
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".worldset-") as tmp:
        stage=Path(tmp)/"data"
        stage.mkdir(mode=0o700)
        for name,digest in records.items():
            src=root/name
            require(src.is_file() and not src.is_symlink() and src.resolve().is_relative_to(root),"backup file missing")
            copy_file(src,stage/name)
            require(file_digest(stage/name)==digest,"backup digest mismatch")
        for uid in {**state["worlds"],**state.get("archived",{})}:
            Worlds(stage).world_root(uid).mkdir(parents=True,exist_ok=True)
        validate_worlds(stage)
        epoch=state.get("activationEpoch",state["revision"])
        require(state["revision"]<2147483646 and epoch<2147483646,"world revision exhausted")
        state["revision"]+=1
        state["activationEpoch"]=epoch+1
        atomic_json(stage/MANIFEST,state)
        publish(stage,dest)
    return {"state":"recovered","worlds":len(state["worlds"]),"archived":len(state.get("archived",{})),"path":str(dest),"legacySceneRoot":str(dest/"legacy-settings/scenes"),"legacyEcologyRoot":str(dest/"legacy-settings/ecology"),"resourceReferences":str(dest/"resource-references.json") if (dest/"resource-references.json").is_file() else None}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=["export","recover"])
    parser.add_argument("--source",required=True)
    parser.add_argument("--destination",required=True)
    parser.add_argument("--legacy-scene-root")
    parser.add_argument("--legacy-ecology-root")
    parser.add_argument("--ota-root")
    parser.add_argument("--confirm-stopped",action="store_true",required=True)
    args=parser.parse_args()
    print(export(args.source,args.destination,args.legacy_scene_root,args.legacy_ecology_root,args.ota_root) if args.operation=="export" else recover(args.source,args.destination))
if __name__=="__main__": main()
