"""Stable user-mode release manager. Installed outside replaceable application slots.
Only locally configured HTTPS source and pinned Ed25519 key; no phone-provided URL/code.
"""
import argparse
from contextlib import closing, ExitStack
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.parse
import zipfile
from pathlib import Path

MAX_ARCHIVE=32*1024*1024
MAX_EXPANDED=64*1024*1024
MAX_FILES=2048
API=1
DEFAULT_SOFTWARE_URL="https://github.com/crazypoo/NeonOcean_Raspberry/releases/latest/download/neonocean-release.zip"
RESTART=75
IDLE,CHECKING,AVAILABLE,QUEUED,INSTALLING,TRIAL,INSTALLED,FAILED,ROLLED_BACK,UP_TO_DATE=range(10)
REQUIRED={"godot/project.godot","deployment/supervisor.py","services/bluez_server.py","services/world_store.py"}

def require(ok,message):
    if not ok:
        raise ValueError(message)

def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def atomic(path,obj):
    path=Path(path)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".update-")
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(obj,f,sort_keys=True,separators=(",",":"),allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
        sync_dir(path.parent)
    finally:
        Path(tmp).unlink(missing_ok=True)

def read(path,default=None):
    path=Path(path)
    if not path.exists():
        return {} if default is None else default
    require(path.stat().st_size<=65536,"state too large")
    return json.loads(path.read_text())

def state(root,**values):
    path=Path(root)/"software-state.json"
    data=read(path,{"phase":IDLE,"current":0,"candidate":0,"highest":0,"error":0})
    data.update(values)
    atomic(path,data)
    return data

def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode()

def safe_name(name):
    return (isinstance(name,str) and len(name)<=240 and
            re.fullmatch(r"(?:godot|services|deployment)/[A-Za-z0-9_./-]+",name) is not None and
            all(p not in ("",".","..",".godot","__pycache__") and not p.startswith(".") for p in name.split("/")))

def verify_signature(raw,sig,key):
    require(len(sig)==64,"signature length")
    result=subprocess.run(["openssl","pkey","-pubin","-in",str(key),"-outform","DER"],capture_output=True,timeout=5)
    require(result.returncode==0 and len(result.stdout)==44 and result.stdout.startswith(bytes.fromhex("302a300506032b6570032100")),"Ed25519 key required")
    with tempfile.TemporaryDirectory() as tmp:
        msg,signature=Path(tmp)/"manifest",Path(tmp)/"signature"
        msg.write_bytes(raw)
        signature.write_bytes(sig)
        result=subprocess.run(["openssl","pkeyutl","-verify","-pubin","-inkey",str(key),"-rawin","-in",str(msg),"-sigfile",str(signature)],capture_output=True,timeout=5)
        require(result.returncode==0,"signature rejected")

def verify_bundle(path,key,min_build=0,destination=None,architecture=None):
    path=Path(path)
    require(0<path.stat().st_size<=MAX_ARCHIVE,"bundle size")
    with zipfile.ZipFile(path) as archive:
        infos=archive.infolist()
        names=[i.filename for i in infos]
        require(len(names)<=MAX_FILES+2 and len(set(names))==len(names),"duplicate or excess files")
        require("manifest.json" in names and "signature.bin" in names,"manifest missing")
        require(sum(i.file_size for i in infos)<=MAX_EXPANDED,"expanded size")
        for item in infos:
            mode=(item.external_attr>>16)&0o170000
            require(not item.is_dir() and mode in (0,stat.S_IFREG) and not item.flag_bits&1 and item.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED),"unsafe archive entry")
            require(item.filename in ("manifest.json","signature.bin") or safe_name(item.filename),"unsafe path")
        require(archive.getinfo("manifest.json").file_size<=256*1024 and archive.getinfo("signature.bin").file_size==64,"manifest bounds")
        raw=archive.read("manifest.json")
        verify_signature(raw,archive.read("signature.bin"),key)
        m=json.loads(raw)
        require(canonical(m)==raw and set(m)=={"format","build","version","architecture","launcherAPI","worldSchema","files"},"manifest schema")
        require(m["format"]==1 and m["launcherAPI"]==API and m["worldSchema"]==2,"incompatible release")
        require(type(m["build"]) is int and min_build<m["build"]<=0xffffffff,"downgrade or replay")
        require(isinstance(m["version"],str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",m["version"]),"version")
        require(m["architecture"] in ("any",architecture or platform.machine()),"architecture")
        files=m["files"]
        require(isinstance(files,dict) and REQUIRED<=set(files) and set(files)==set(names)-{"manifest.json","signature.bin"},"file manifest mismatch")
        for name,digest in files.items():
            require(safe_name(name) and isinstance(digest,str) and re.fullmatch(r"[0-9a-f]{64}",digest),"file metadata")
            data=archive.read(name)
            require(hashlib.sha256(data).hexdigest()==digest,"file digest mismatch")
            if destination is not None:
                out=Path(destination)/name
                out.parent.mkdir(parents=True,exist_ok=True)
                with out.open("xb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
        return m

class HTTPSOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        require(urllib.parse.urlsplit(newurl).scheme=="https","insecure redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def download(url,target):
    parsed=urllib.parse.urlsplit(url)
    require(parsed.scheme=="https" and parsed.hostname and not parsed.username and not parsed.password,"HTTPS release URL required")
    deadline=time.monotonic()+180
    opener=urllib.request.build_opener(HTTPSOnly())
    with opener.open(urllib.request.Request(url,headers={"User-Agent":"NeonOcean/1"}),timeout=10) as response, Path(target).open("wb") as f:
        require(urllib.parse.urlsplit(response.geturl()).scheme=="https","insecure response")
        total=0
        while True:
            require(time.monotonic()<deadline,"download timeout")
            chunk=response.read(65536)
            if not chunk: break
            total+=len(chunk)
            require(total<=MAX_ARCHIVE,"download too large")
            f.write(chunk)
        f.flush()
        os.fsync(f.fileno())

def check(root,url,key):
    root=Path(root)
    data=read(root/"software-state.json")
    fd,name=tempfile.mkstemp(dir=root,prefix=".download-")
    os.close(fd)
    tmp=Path(name)
    try:
        download(url,tmp)
        # Equal build is up-to-date, never install older/equal packages.
        m=verify_bundle(tmp,key)
        if m["build"]<=max(data.get("current",0),data.get("highest",0)):
            (root/"candidate.zip").unlink(missing_ok=True)
            return state(root,phase=UP_TO_DATE,candidate=0,error=0)
        os.replace(tmp,root/"candidate.zip")
        sync_dir(root)
        return state(root,phase=AVAILABLE,candidate=m["build"],error=0)
    finally:
        tmp.unlink(missing_ok=True)

def point(link,target):
    link=Path(link)
    require(not link.exists() or link.is_symlink(),"release pointer must be symlink")
    tmp=link.with_name(link.name+".new")
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(Path(target).resolve(strict=True),target_is_directory=True)
    os.replace(tmp,link)
    sync_dir(link.parent)

def trial_world(master,record=None):
    """Stable launcher cannot import the replaceable application services."""
    master=Path(master)
    path=master/"worlds-v1.json"
    manifest={}
    if path.exists():
        require(path.stat().st_size<=32768,"world manifest size")
        manifest=read(path)
        require(manifest.get("schemaVersion")==1 and isinstance(manifest.get("worlds"),dict),"world manifest")
    active=manifest.get("active","legacy")
    require(active=="legacy" or (isinstance(active,str) and re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",active) and active in manifest.get("worlds",{})),"invalid active world")
    require(not manifest.get("pending") and not (manifest.get("last") or {}).get("state")=="activating","world transition pending")
    if record is not None:
        # Old trial journals are safe only for legacy worlds.
        require(record.get("worldId","legacy")==active and record.get("worldRevision",manifest.get("revision",0))==manifest.get("revision",0),"trial world changed; manual recovery required")
    return active,manifest.get("revision",0),master if active=="legacy" else master/"instances"/active/"world"

def trial_roots(master):
    """Enumerate bounded world DB roots while holding the master lock."""
    master=Path(master)
    path=master/"worlds-v1.json"
    manifest=read(path) if path.exists() else {"worlds":{"legacy":{}}}
    rows=manifest.get("worlds")
    require(isinstance(rows,dict) and 1<=len(rows)<=8 and "legacy" in rows,"world set invalid")
    archived=manifest.get("archived",{})
    require(isinstance(archived,dict) and len(archived)<=24 and not set(archived)&set(rows),"archived world set invalid")
    rows={**rows,**archived}
    roots={}
    for uid in sorted(rows):
        require(uid=="legacy" or re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",uid),"world ID invalid")
        root=master if uid=="legacy" else master/"instances"/uid/"world"
        require(root.is_dir() and root.resolve().is_relative_to(master.resolve()),"world root missing or outside master")
        roots[uid]=root
    return roots

def file_digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest() if hasattr(hashlib,"file_digest") else _stream_digest(f)

def _stream_digest(f):
    h=hashlib.sha256()
    for chunk in iter(lambda:f.read(1024*1024),b""):
        h.update(chunk)
    return h.hexdigest()

def trial_config_paths(master,roots,env):
    """Enumerate only known per-world policy/bootstrap paths, never trust data."""
    base=Path(env.get("XDG_DATA_HOME",Path.home()/".local/share"))/"neonocean"
    policies=("mode.json","lifetime.json","ecology.json","combat.json","balance-policy.json")
    paths={}
    for uid,world in roots.items():
        scenes=Path(env.get("NEONOCEAN_SCENE_ROOT",str(base/"scenes"))) if uid=="legacy" else world.parent/"scenes"
        ecology=Path(env.get("NEONOCEAN_ECOLOGY_ROOT",str(base/"ecology"))) if uid=="legacy" else world.parent/"ecology"
        paths[uid+"/bootstrap-request.json"]=world/"bootstrap-request.json"
        paths[uid+"/scenes.json"]=scenes/"scenes.json"
        for policy in policies: paths[uid+"/"+policy]=ecology/policy
    return paths

def backup_trial_configs(root,paths):
    dest=Path(root)/"trial-configs"
    if dest.exists():
        require(dest.is_dir() and not dest.is_symlink(),"trial config directory invalid")
        shutil.rmtree(dest)
    dest.mkdir(mode=0o700)
    records={}
    for name,src in paths.items():
        require(not src.is_symlink(),"unsafe trial config")
        if not src.exists():
            records[name]={"sha256":None}
            continue
        require(src.is_file() and src.stat().st_size<=1024*1024,"trial config size")
        target=dest/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,target)
        os.chmod(target,0o600)
        with target.open("rb") as file: os.fsync(file.fileno())
        records[name]={"sha256":file_digest(target)}
    for folder,_,_ in os.walk(dest,topdown=False): sync_dir(folder)
    sync_dir(Path(root))
    return records

def validate_trial_configs(root,paths,records):
    require(isinstance(records,dict) and set(paths)==set(records),"trial config set changed")
    dest=Path(root)/"trial-configs"
    for name,row in records.items():
        require(isinstance(row,dict) and set(row)=={"sha256"},"invalid trial config record")
        source=dest/name
        require(not source.is_symlink() and not paths[name].is_symlink(),"unsafe trial config path")
        if row["sha256"] is None:
            require(not source.exists(),"unexpected trial config")
        else:
            require(source.is_file() and source.stat().st_size<=1024*1024 and file_digest(source)==row["sha256"],"trial config digest mismatch")

def restore_trial_configs(root,paths,records):
    validate_trial_configs(root,paths,records)
    for name,row in records.items():
        target=paths[name]
        if row["sha256"] is None:
            if target.exists():
                target.unlink()
                sync_dir(target.parent)
            continue
        target.parent.mkdir(parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(dir=target.parent,prefix=".trial-config-")
        try:
            with os.fdopen(fd,"wb") as out, (Path(root)/"trial-configs"/name).open("rb") as inp:
                shutil.copyfileobj(inp,out)
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp,target)
            sync_dir(target.parent)
        finally:
            Path(tmp).unlink(missing_ok=True)

def shared_external_fence(root):
    """Stable path outside the world master, including instance worlds.

    Presence is a quarantine barrier, not a restart credential. Keep this
    derivation identical for stable launcher and application world guards.
    """
    root=Path(root).resolve()
    master=root
    if (root.name=="world" and root.parent.parent.name=="instances"
            and re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",root.parent.name)):
        master=root.parent.parent.parent
    digest=hashlib.sha256(os.fsencode(str(root))).hexdigest()
    return master.parent/(".neonocean-shared-quarantine-"+digest)/"hold.json"

def require_shared_external_clear(root):
    path=shared_external_fence(root)
    # Invalid directory, symlink, or unreadable path must fail closed.
    try:
        st=path.parent.lstat()
    except FileNotFoundError:
        return
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o077,
            "shared migration evidence active; invalid external quarantine")
    # Even a directory created before hold publication is a barrier.
    raise ValueError("shared migration evidence active; retained external quarantine")

def require_no_shared_reservation(path):
    """Stable launcher is standalone; recognize fence presence without
    importing replaceable application code. Unknown/corrupt markers block."""
    path=Path(path)
    seal=path.parent/"shared-ownership-seal-v1.json"
    require(not (seal.exists() or seal.is_symlink()),"shared ownership seal active; offline recovery required")
    require_shared_external_clear(path.parent)
    if not path.exists(): return
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
        require(not db.execute("SELECT 1 FROM sqlite_master WHERE name IN ('shared_birth_fenced_v1','shared_birth_fenced_peer_v1','shared_gestation_commit_v1','shared_native_gestation_candidate_v1','shared_gestation_progress_v1','shared_birth_outcome_v1')").fetchone(),
                "shared birth reservation active; offline recovery required")
        require(not db.execute("SELECT 1 FROM sqlite_master WHERE name='shared_resident_escrow_v2'").fetchone(),
                "shared v2 enrollment active; coordinated recovery required")
        require(not db.execute("SELECT 1 FROM sqlite_master WHERE name IN ('shared_offline_apply_v1','shared_mineral_escrow_v1')").fetchone(),
                "shared migration evidence active; offline recovery required")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='metadata'").fetchone():
            require(not db.execute("SELECT 1 FROM metadata WHERE key='shared_maintenance_v1'").fetchone(),
                    "shared maintenance reservation active; cancel offline before software trial or recovery")

def v2_code_only_requested(roots,env):
    """Explicit code-only trial for a bounded world set with V2 authority."""
    if env.get("NEONOCEAN_SHARED_OTA_CODE_ONLY")!="1" or env.get("NEONOCEAN_LAUNCHER_SHARED_CODE_ONLY")!="1":
        return False
    if not roots or len(roots)>32: return False
    enrolled=False
    for world in roots.values():
        world=Path(world);directory=shared_external_fence(world).parent
        marker=directory/"v2.json"
        if not marker.is_file() or marker.is_symlink():
            require_no_shared_reservation(world/"world.sqlite3")
            require((world/"world.sqlite3").is_file() and not (world/"world.sqlite3").is_symlink(),"ordinary world DB missing")
            continue
        enrolled=True
        require(not (world/"shared-ownership-seal-v1.json").exists() and not (world/"shared-ownership-seal-v1.json").is_symlink(),"shared legacy seal active")
        require(not (directory/"hold.json").exists() and not (directory/"hold.json").is_symlink(),"shared legacy hold active")
        st=directory.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o077,"shared V2 directory invalid")
        require((world/"world.sqlite3").is_file() and not (world/"world.sqlite3").is_symlink(),"shared V2 DB missing")
    return enrolled

def ordinary_reader_anchor(repo,world,database):
    """Use actual old/candidate WorldStore readers without running migrations."""
    require_no_shared_reservation(Path(world)/"world.sqlite3")
    require_no_shared_reservation(database)
    code="""import hashlib,json,sqlite3,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from services.world_store import WorldStore,SCHEMA
s=WorldStore.__new__(WorldStore)
s.root=Path(sys.argv[2]);s.path=Path(sys.argv[3])
s.db=sqlite3.connect(s.path.as_uri()+'?mode=ro',uri=True)
try:
    s.db.execute('PRAGMA query_only=ON')
    s.db.execute('BEGIN')
    schema=s.db.execute('PRAGMA user_version').fetchone()[0]
    if schema>SCHEMA or s.db.execute('PRAGMA quick_check').fetchone()!=('ok',): raise ValueError('ordinary DB schema/integrity')
    snap=s.load()
    if not snap or snap['snapshotId']!=snap['headSnapshotId'] or snap['recovered']: raise ValueError('ordinary DB head')
    raw,digest=s.db.execute('SELECT payload,digest FROM snapshots WHERE id=?',(snap['snapshotId'],)).fetchone()
    if hashlib.sha256(raw).hexdigest()!=digest: raise ValueError('ordinary DB digest')
    print(json.dumps({'ordinary':True,'head':snap['snapshotId'],'digest':digest,'schema':schema},sort_keys=True))
finally: s.close()
"""
    try:
        result=subprocess.run([sys.executable,"-I","-B","-c",code,str(Path(repo).resolve(strict=True)),str(Path(world).resolve(strict=True)),str(Path(database).resolve(strict=True))],capture_output=True,text=True,check=True,timeout=30)
        value=json.loads(result.stdout)
    except (OSError,subprocess.SubprocessError,ValueError) as exc:
        raise ValueError("ordinary OTA reader rejected live head") from exc
    require(isinstance(value,dict) and set(value)=={"ordinary","head","digest","schema"} and value["ordinary"] is True
            and type(value["head"]) is int and value["head"]>0 and type(value["schema"]) is int and value["schema"]>=0
            and isinstance(value["digest"],str) and re.fullmatch(r"[0-9a-f]{64}",value["digest"]),"ordinary OTA anchor shape")
    return value

def world_reader_anchor(repo,world,database):
    marker=shared_external_fence(world).parent/"v2.json"
    if marker.is_file() and not marker.is_symlink(): return v2_reader_anchor(repo,world,database)
    return ordinary_reader_anchor(repo,world,database)

def v2_reader_anchor(repo,world,database):
    """Run trusted installed or signature-verified candidate reader, not imports
    from the replaceable release in the stable launcher process.
    """
    repo=Path(repo).resolve(strict=True);world=Path(world).resolve(strict=True)
    database=Path(database).resolve(strict=True)
    require((repo/"services/shared_v2_store.py").is_file(),"candidate lacks V2 ownership reader")
    code=("import sys,sqlite3,json;from pathlib import Path;"
          "sys.path.insert(0,sys.argv[1]);from services.shared_v2_store import ota_anchor;"
          "db=sqlite3.connect(Path(sys.argv[3]).as_uri()+'?mode=ro',uri=True);"
          "db.execute('BEGIN');print(json.dumps(ota_anchor(Path(sys.argv[2]),db),sort_keys=True,separators=(',',':')));db.close()")
    try:
        result=subprocess.run([sys.executable,"-I","-B","-c",code,str(repo),str(world),str(database)],
                              capture_output=True,text=True,check=True,timeout=30)
        value=json.loads(result.stdout)
    except (OSError,subprocess.SubprocessError,ValueError) as exc:
        raise ValueError("shared V2 reader rejected live authority") from exc
    require(isinstance(value,dict) and value.get("version")==1 and set(value) in
            ({"version","scope","checkpoint","receipts"},{"version","scope","checkpoint","receipts","cancellations"})
            and len(canonical(value))<=24000,"shared V2 anchor shape or budget")
    cp=value["checkpoint"]
    require(isinstance(cp,dict) and set(cp)=={"version","enrollmentDigest","head","digest","journalDigest"}
            and cp["version"]==2 and type(cp["head"]) is int and cp["head"]>0
            and all(isinstance(v,str) and re.fullmatch(r"[0-9a-f]{64}",v) for v in (value["scope"],cp["enrollmentDigest"],cp["digest"],cp["journalDigest"]))
            and isinstance(value["receipts"],dict) and isinstance(value.get("cancellations",{}),dict),"shared V2 checkpoint shape")
    return value

def require_v2_monotonic_trial(before,after):
    require(before["scope"]==after["scope"] and before["receipts"]==after["receipts"]
            and before.get("cancellations",{})==after.get("cancellations",{})
            and before["checkpoint"]["enrollmentDigest"]==after["checkpoint"]["enrollmentDigest"]
            and before["checkpoint"]["journalDigest"]==after["checkpoint"]["journalDigest"]
            and after["checkpoint"]["head"]>=before["checkpoint"]["head"]
            and (after["checkpoint"]["head"]!=before["checkpoint"]["head"] or after["checkpoint"]["digest"]==before["checkpoint"]["digest"]),
            "shared V2 trial changed ownership or rewound head")

def recover_v2_trial_save_locked(repo,world,anchor):
    """Use the installed old reader to recover ONLY an exact ordinary save.

    The launcher holds supervisor, manifest and engine locks. A retained
    migration candidate is not an ordinary trial save and must never be
    replayed merely to enable software rollback.
    """
    repo=Path(repo).resolve(strict=True);world=Path(world).resolve(strict=True)
    code="""import json,sqlite3,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from services import shared_v2_store as v
world=Path(sys.argv[2])
anchor=json.load(sys.stdin)
db=sqlite3.connect((world/'world.sqlite3').as_uri()+'?mode=ro',uri=True)
try:
    db.execute('BEGIN')
    authority,pending=v.guard(world,db,replay=True)
    if authority['scope']!=anchor['scope']:
        raise ValueError('trial scope mismatch')
    if pending is not None:
        if pending['event'] is not None:
            raise ValueError('trial pending ownership transaction')
        for point in (pending['previous'],pending['next']):
            for field in ('enrollmentDigest','journalDigest'):
                if point[field]!=anchor['checkpoint'][field]:
                    raise ValueError('trial pending ownership mismatch')
        if pending['previous']['head']<anchor['checkpoint']['head'] or (pending['previous']['head']==anchor['checkpoint']['head'] and pending['previous']['digest']!=anchor['checkpoint']['digest']):
            raise ValueError('trial pending head rewind')
finally:
    db.close()
if pending is not None:
    v.recover_pending(world)
"""
    try:
        subprocess.run([sys.executable,"-I","-B","-c",code,str(repo),str(world)],
                       input=json.dumps(anchor),text=True,capture_output=True,check=True,timeout=45)
    except (OSError,subprocess.SubprocessError) as exc:
        raise ValueError("shared V2 trial pending save recovery refused") from exc

def validate_v2_trial_locked(root,world,j,roots,*,both=True):
    anchors=j.get("sharedCodeOnlyAnchors")
    if anchors is None: anchors={"legacy":j["sharedCodeOnlyAnchor"]}
    require(isinstance(anchors,dict) and set(roots)==set(anchors)==set(j["worldBackups"])
            and roots.get(j["worldId"])==Path(world),"shared V2 trial world set changed")
    # Check every frozen digest before attempting any exact pending replay.
    for uid in roots:
        backup=Path(root)/"trial-worlds"/(uid+".sqlite3")
        require(backup.is_file() and not backup.is_symlink() and file_digest(backup)==j["worldBackups"][uid]["sha256"],
                "shared V2 frozen backup digest mismatch")
    result={}
    for uid,path in roots.items():
        live=Path(path)/"world.sqlite3"
        anchor=anchors[uid]
        if anchor.get("ordinary") is True:
            old=ordinary_reader_anchor(j["old"],path,live)
            require(old["head"]>=anchor["head"] and (old["head"]!=anchor["head"] or old["digest"]==anchor["digest"]),"ordinary trial head rewind")
            if both: require(ordinary_reader_anchor(j["new"],path,live)==old,"ordinary trial readers disagree")
        else:
            recover_v2_trial_save_locked(j["old"],path,anchor)
            old=v2_reader_anchor(j["old"],path,live)
            if both:
                new=v2_reader_anchor(j["new"],path,live)
                require(old==new,"shared V2 trial readers disagree")
            require_v2_monotonic_trial(anchor,old)
        result[uid]=old
    return result

def backup_world_set(root,roots,*,v2_code_only=False):
    # Stage the entire set before the trial journal is published. A crash
    # before publication cannot change the active release pointer or any DB.
    root=Path(root)
    destination=root/"trial-worlds"
    require(not (root/"trial.json").exists(),"unresolved trial")
    if v2_code_only:
        require(bool(roots) and len(roots)<=32,"shared V2 backup world set")
    else:
        for world in roots.values(): require_no_shared_reservation(Path(world)/"world.sqlite3")
    if destination.exists():
        require(destination.is_dir() and not destination.is_symlink(),"backup directory invalid")
        shutil.rmtree(destination)
    destination.mkdir(mode=0o700)
    records={}
    for uid,world in roots.items():
        backup=destination/(uid+".sqlite3")
        existed=backup_world(world,backup)
        if existed:
            with closing(sqlite3.connect(backup.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                require(db.execute("PRAGMA quick_check").fetchone()==("ok",),"trial backup integrity")
        records[uid]={"existed":existed,"sha256":file_digest(backup) if existed else None}
    sync_dir(destination)
    sync_dir(root)
    return records

def has_hereditary_wire(data):
    if data.get("adaptation") is not None:
        return True
    world,life=data.get("world",{}),data.get("life",{})
    return (any(isinstance(row,dict) and "genomeF64" in row for row in world.get("creatures",[]))
            or any(isinstance(row,dict) and "genomeF64" in row for row in life.get("lineage",{}).values())
            or any(isinstance(row,dict) and any(k in row for k in ("geneticsVersion","genome_aF64","genome_bF64"))
                   for row in life.get("broods",[])))

def hereditary_wire_preflight(dest,data):
    """Use the candidate's own validators, never the installed revision."""
    for name in ("adaptation_contract.py","evolution_contract.py"):
        require((Path(dest)/"services"/name).is_file(),"candidate lacks hereditary wire validator "+name)
    code=("import json,sys;sys.path.insert(0,sys.argv[1]);"
          "from services import adaptation_contract,evolution_contract;"
          "d=json.load(sys.stdin);"
          "adaptation_contract.validate(d.get('adaptation'),d['world']);"
          "evolution_contract.validate(d['world'],d['life'])")
    try:
        subprocess.run([sys.executable,"-I","-c",code,str(Path(dest).resolve())],
                       input=json.dumps(data,allow_nan=False),text=True,capture_output=True,check=True,timeout=30)
    except (OSError,subprocess.SubprocessError) as exc:
        raise ValueError("candidate rejects hereditary wire schema") from exc

def cognition_renderer_preflight(dest,raw,env):
    """Restore the detached exact head with the candidate Godot reader.
    A successful headless restore is not a graphical/hardware certificate.
    """
    dest=Path(dest).resolve()
    require((dest/"godot/core/ota_cognition_preflight.gd").is_file(),"candidate lacks cognition renderer restore probe")
    require(isinstance(raw,bytes) and len(raw)<=16*1024*1024,"cognition renderer snapshot size")
    clean={k:v for k,v in env.items() if not k.startswith("NEONOCEAN_")}
    with tempfile.TemporaryDirectory(prefix="neonocean-cognition-restore-") as home:
        clean.update(HOME=home,XDG_DATA_HOME=home+"/data",XDG_CONFIG_HOME=home+"/config",XDG_CACHE_HOME=home+"/cache")
        path=Path(home)/"snapshot.json"
        path.write_bytes(raw)
        try:
            result=subprocess.run([env.get("GODOT_BIN","godot"),"--headless","--path",str(dest/"godot"),"--script","res://core/ota_cognition_preflight.gd","--",str(path)],
                                  cwd=dest,env=clean,timeout=60,capture_output=True,text=True,check=True)
        except (OSError,subprocess.SubprocessError) as exc:
            error=ValueError("candidate cognition renderer restore failed")
            if env.get("NEONOCEAN_COGNITION_RESTORE_DIAGNOSTICS")=="1":
                # Only the explicitly requested isolated acceptance run may
                # expose bounded engine diagnostics, not production OTA status.
                for channel in ("stdout","stderr"):
                    detail=getattr(exc,channel,None)
                    if isinstance(detail,bytes):
                        detail=detail.decode("utf-8",errors="replace")
                    if detail:
                        error.add_note("Godot "+channel+": "+detail[-4096:])
            raise error from exc
        output=result.stdout+"\n"+result.stderr
        markers=result.stdout.splitlines()
        hereditary=has_hereditary_wire(json.loads(raw))
        if ("COGNITION OTA restore: PASS" not in markers
                or (hereditary and "ADAPTATION OTA restore: PASS" not in markers)
                or any(marker in output for marker in ("SCRIPT ERROR","Parse Error","ERROR:"))):
            error=ValueError("candidate cognition renderer restore failed")
            if env.get("NEONOCEAN_COGNITION_RESTORE_DIAGNOSTICS")=="1":
                error.add_note("Godot output: "+output[-8192:])
            raise error

def cognition_trial_preflight(root,dest,records,env=None):
    """Check every frozen cognition-bearing backup using both candidate readers.
    No live DB writes and no recovered older head.
    """
    env=os.environ if env is None else env
    for uid,row in records.items():
        if not row["existed"]:
            continue
        backup=Path(root)/"trial-worlds"/(uid+".sqlite3")
        require(file_digest(backup)==row["sha256"],"trial backup digest mismatch")
        with closing(sqlite3.connect(backup.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='snapshots'").fetchone():
                continue
            head=db.execute("SELECT payload,digest FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
        if head is None:
            continue
        raw,digest=head
        require(isinstance(raw,bytes) and len(raw)<=16*1024*1024 and hashlib.sha256(raw).hexdigest()==digest,"trial snapshot head invalid")
        data=json.loads(raw)
        hereditary=has_hereditary_wire(data)
        if hereditary:
            hereditary_wire_preflight(dest,data)
        if data.get("cognition") is None and not any("orca_population_model" in c for c in data.get("world",{}).get("creatures",[]) if isinstance(c,dict)):
            if hereditary:
                cognition_renderer_preflight(dest,raw,env)
            continue
        require((Path(dest)/"services/cognition_contract.py").is_file(),"candidate lacks cognition wire validator")
        payload=json.dumps({"cognition":data.get("cognition"),"world":data["world"],"ecology":data["ecology"]},allow_nan=False)
        code=("import json,sys;sys.path.insert(0,sys.argv[1]);"
              "from services.cognition_contract import validate;"
              "d=json.load(sys.stdin);validate(d['cognition'],d['world'],d['ecology'])")
        try:
            subprocess.run([sys.executable,"-I","-c",code,str(Path(dest).resolve())],
                           input=payload,text=True,capture_output=True,check=True,timeout=30)
        except (OSError,subprocess.SubprocessError) as exc:
            raise ValueError("candidate rejects cognition wire schema") from exc
        cognition_renderer_preflight(dest,raw,env)

def restore_world_set(root,roots,records):
    # Validate every backup before touching any live DB. If power is lost
    # during restoration, the durable trial journal remains and recovery
    # repeats the entire set before the old supervisor is started.
    require(isinstance(records,dict) and set(roots)==set(records),"trial world set changed")
    directory=Path(root)/"trial-worlds"
    # All current worlds must pass before any rollback replacement.
    for world in roots.values(): require_no_shared_reservation(Path(world)/"world.sqlite3")
    for uid,row in records.items():
        require(isinstance(row,dict) and type(row.get("existed")) is bool,"invalid backup record")
        backup=directory/(uid+".sqlite3")
        if row["existed"]:
            require(backup.is_file() and not backup.is_symlink() and file_digest(backup)==row.get("sha256"),"rollback backup digest mismatch")
            require_no_shared_reservation(backup)
            with closing(sqlite3.connect(backup.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                require(db.execute("PRAGMA quick_check").fetchone()==("ok",),"rollback backup integrity")
        else:
            require(row.get("sha256") is None and not backup.exists(),"unexpected backup")
    for uid,world in roots.items():
        restore_world(world,directory/(uid+".sqlite3"),records[uid]["existed"])

def backup_world(world,backup):
    world=Path(world)
    src=world/"world.sqlite3"
    if not src.exists():
        return False
    with closing(sqlite3.connect(src)) as a, closing(sqlite3.connect(backup)) as b:
        a.backup(b)
    with Path(backup).open("rb") as f: os.fsync(f.fileno())
    sync_dir(Path(backup).parent)
    return True

def restore_world(world,backup,existed):
    world=Path(world)
    world.mkdir(parents=True,exist_ok=True)
    dest=world/"world.sqlite3"
    require_no_shared_reservation(dest)
    if existed:
        require(Path(backup).is_file(),"rollback backup missing")
        require_no_shared_reservation(backup)
        tmp=world/".release-restore.sqlite3"
        shutil.copyfile(backup,tmp)
        with tmp.open("rb") as f: os.fsync(f.fileno())
        os.replace(tmp,dest)
    else:
        dest.unlink(missing_ok=True)
    for suffix in ("-wal","-shm"):
        Path(str(dest)+suffix).unlink(missing_ok=True)
    sync_dir(world)

def smoke(dest,env):
    clean={k:v for k,v in env.items() if not k.startswith("NEONOCEAN_")}
    with tempfile.TemporaryDirectory(prefix="neonocean-smoke-") as home:
        clean.update(HOME=home,XDG_DATA_HOME=home+"/data",XDG_CONFIG_HOME=home+"/config",XDG_CACHE_HOME=home+"/cache")
        result=subprocess.run([env.get("GODOT_BIN","godot"),"--headless","--path",str(dest/"godot"),"--quit-after","30"],cwd=dest,env=clean,timeout=60,capture_output=True,text=True)
        require(result.returncode==0 and not any(x in result.stdout+result.stderr for x in ("SCRIPT ERROR","Parse Error","ERROR:")),"release smoke failed")
    result=subprocess.run([sys.executable,"-m","compileall","-q","services","deployment"],cwd=dest,env=clean,timeout=30,capture_output=True)
    require(result.returncode==0,"Python compile failed")

def preflight_space(root,roots,env):
    """Advisory preflight before shutdown; activation repeats checks under lock."""
    root=Path(root)
    master=roots.get("legacy")
    require(master is not None,"legacy world root missing")
    # Advisory rejection before the running engine is asked to shut down.
    # The stable launcher repeats this under all world locks at activation.
    if not v2_code_only_requested(roots,env):
        for world_root in roots.values(): require_no_shared_reservation(Path(world_root)/"world.sqlite3")
    paths=trial_config_paths(master,roots,env)
    database_bytes=sum(p.stat().st_size for folder in roots.values() for p in (folder/"world.sqlite3",folder/"world.sqlite3-wal") if p.is_file())
    config_bytes=sum(p.stat().st_size for p in paths.values() if p.is_file())
    need=MAX_EXPANDED*3+database_bytes*2+config_bytes*2+64*1024*1024
    require(shutil.disk_usage(root).free>=need,"insufficient release and world backup space")
    return need

def activate(root,world,key,env):
    import fcntl
    master=Path(world)
    master.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (master/"supervisor.lock").open("a") as supervisor, (master/"worlds.lock").open("a") as worlds:
        fcntl.flock(supervisor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        fcntl.flock(worlds,fcntl.LOCK_EX|fcntl.LOCK_NB)
        world_id,revision,selected=trial_world(master)
        roots=trial_roots(master)
        require(roots[world_id]==selected,"active world root mismatch")
        with ExitStack() as stack:
            for path in roots.values():
                lock=stack.enter_context((path/"engine.lock").open("a"))
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            return activate_locked(root,selected,key,env,world_id,revision,roots)

def activate_locked(root,world,key,env,world_id="legacy",revision=0,roots=None):
    root=Path(root)
    current=root/"current"
    old=current.resolve(strict=True)
    old_state=read(root/"software-state.json")
    require(old_state.get("phase")==QUEUED,"no queued release")
    # Reject escrow and other retained authority before extracting or smoking a candidate.
    roots=roots or {world_id:Path(world)}
    code_only=v2_code_only_requested(roots,env)
    if code_only:
        anchors={uid:world_reader_anchor(old,path,Path(path)/"world.sqlite3") for uid,path in roots.items()}
        scopes=[a["scope"] for a in anchors.values() if not a.get("ordinary")]
        require(len(set(scopes))==len(scopes),"shared V2 duplicate authority scope")
    else:
        for world_root in roots.values(): require_no_shared_reservation(Path(world_root)/"world.sqlite3")
    state(root,phase=INSTALLING,error=0)
    releases=root/"releases"
    releases.mkdir(exist_ok=True)
    require(shutil.disk_usage(root).free>=MAX_EXPANDED*3,"insufficient disk space")
    with tempfile.TemporaryDirectory(dir=releases,prefix=".stage-") as stage:
        stage=Path(stage)
        m=verify_bundle(root/"candidate.zip",key,max(old_state.get("current",0),old_state.get("highest",0)),stage)
        require(m["build"]==old_state.get("candidate"),"candidate changed")
        smoke(stage,env)
        dest=releases/str(m["build"])
        if dest.exists():
            require(dest.is_dir() and not dest.is_symlink() and dest.resolve() not in {old,(root/"previous").resolve()},"release already in use")
            shutil.rmtree(dest)
        # Copy/rename verified tree, then persist pointer journal before switching.
        for folder,dirs,files in os.walk(stage,topdown=False):
            sync_dir(folder)
        os.replace(stage,dest)
        sync_dir(releases)
    roots=roots or {world_id:Path(world)}
    master=roots.get("legacy",Path(world))
    config_paths=trial_config_paths(master,roots,env)
    config_scope=hashlib.sha256(canonical({k:str(v.absolute()) for k,v in config_paths.items()})).hexdigest()
    # Estimate actual databases including WAL, not only bundle extraction.
    db_bytes=sum(p.stat().st_size for world_root in roots.values() for p in (world_root/"world.sqlite3",world_root/"world.sqlite3-wal") if p.is_file())
    config_bytes=sum(p.stat().st_size for p in config_paths.values() if p.is_file())
    require(shutil.disk_usage(root).free>=db_bytes*2+config_bytes*2+64*1024*1024,"insufficient world backup space")
    records=backup_world_set(root,roots,v2_code_only=code_only)
    if code_only:
        for uid,path in roots.items():
            backup=root/"trial-worlds"/(uid+".sqlite3")
            anchor=anchors[uid]
            require(world_reader_anchor(old,path,backup)==anchor and world_reader_anchor(dest,path,backup)==anchor
                    and world_reader_anchor(old,path,Path(path)/"world.sqlite3")==anchor,"shared V2 frozen candidate mismatch")
    cognition_trial_preflight(root,dest,records,env)
    config_records=backup_trial_configs(root,config_paths)
    journal={"old":str(old),"new":str(dest),"oldBuild":old_state.get("current",0),"newBuild":m["build"],"worldExisted":records[world_id]["existed"],"worldId":world_id,"worldRevision":revision,"worldBackups":records,"configBackups":config_records,"configScope":config_scope}
    if code_only:
        # Keep the legacy single-world journal readable by the prior launcher.
        if set(anchors)=={"legacy"}: journal["sharedCodeOnlyAnchor"]=anchors["legacy"]
        else: journal["sharedCodeOnlyAnchors"]=anchors
    require(len(canonical(journal))<=65536,"trial journal exceeds stable reader budget")
    atomic(root/"trial.json",journal)
    state(root,phase=TRIAL,highest=m["build"],candidate=m["build"])
    point(root/"previous",old)
    point(current,dest)
    return journal

def rollback(root,world):
    import fcntl
    master=Path(world)
    master.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (master/"supervisor.lock").open("a") as supervisor, (master/"worlds.lock").open("a") as worlds:
        fcntl.flock(supervisor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        fcntl.flock(worlds,fcntl.LOCK_EX|fcntl.LOCK_NB)
        j=read(Path(root)/"trial.json")
        if not j: return
        _,_,selected=trial_world(master,j)
        roots=trial_roots(master)
        require(selected.is_dir(),"trial world root missing")
        with ExitStack() as stack:
            for path in roots.values():
                lock=stack.enter_context((path/"engine.lock").open("a"))
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            return rollback_locked(root,selected,roots,os.environ)

def rollback_locked(root,world,roots=None,env=None):
    root=Path(root)
    j=read(root/"trial.json")
    if not j: return
    # On interrupted activation, the pointer may still be old and world unmodified.
    if (root/"current").resolve(strict=True)==Path(j["new"]):
        if "sharedCodeOnlyAnchor" in j or "sharedCodeOnlyAnchors" in j:
            # Code-only rollback intentionally retains the latest ecological
            # saves, configuration and authoritative external checkpoint.
            # Rewinding either SQLite or the retained head is forbidden.
            validate_v2_trial_locked(root,world,j,roots or {"legacy":Path(world)},both=False)
        elif "worldBackups" in j:
            scoped_roots=roots or {j["worldId"]:Path(world)}
            configs=trial_config_paths(scoped_roots.get("legacy",Path(world)),scoped_roots,env if env is not None else os.environ)
            if "configBackups" in j:
                require(hashlib.sha256(canonical({k:str(v.absolute()) for k,v in configs.items()})).hexdigest()==j.get("configScope"),"trial config roots changed; restore original environment")
                validate_trial_configs(root,configs,j["configBackups"])
            restore_world_set(root,scoped_roots,j["worldBackups"])
            if "configBackups" in j:
                restore_trial_configs(root,configs,j["configBackups"])
        else:
            require(roots is None or len(roots)==1,"old trial lacks coordinated backups")
            restore_world(world,root/"trial-world.sqlite3",j["worldExisted"])
    point(root/"current",j["old"])
    state(root,phase=ROLLED_BACK,current=j["oldBuild"],candidate=j["newBuild"],highest=j["newBuild"],error=3)
    (root/"trial.json").unlink(missing_ok=True)
    sync_dir(root)
    failed=Path(j["new"])
    if failed.parent==root/"releases" and failed.name.isdecimal() and failed.is_dir() and not failed.is_symlink():
        shutil.rmtree(failed)

def commit(root,j,world=None):
    root=Path(root)
    if ("sharedCodeOnlyAnchor" in j or "sharedCodeOnlyAnchors" in j) and read(root/"committed.json").get("build")!=j["newBuild"]:
        require(world is not None,"shared V2 commit requires stopped world")
        import fcntl
        master=Path(world)
        with (master/"supervisor.lock").open("a") as supervisor,(master/"worlds.lock").open("a") as worlds:
            fcntl.flock(supervisor,fcntl.LOCK_EX|fcntl.LOCK_NB)
            fcntl.flock(worlds,fcntl.LOCK_EX|fcntl.LOCK_NB)
            roots=trial_roots(master)
            uid,revision,selected=trial_world(master)
            require(uid==j["worldId"] and revision==j["worldRevision"],"shared V2 trial manifest changed")
            with ExitStack() as stack:
                for path in roots.values():
                    engine=stack.enter_context((path/"engine.lock").open("a"))
                    fcntl.flock(engine,fcntl.LOCK_EX|fcntl.LOCK_NB)
                validate_v2_trial_locked(root,selected,j,roots)
                atomic(root/"committed.json",{"build":j["newBuild"]})
    # Durable commit marker: after this, restart recovery must not restore the old world.
    atomic(root/"committed.json",{"build":j["newBuild"]})
    state(root,phase=INSTALLED,current=j["newBuild"],candidate=0,highest=j["newBuild"],error=0)
    (root/"trial.json").unlink(missing_ok=True)
    (root/"candidate.zip").unlink(missing_ok=True)
    keep={(root/"current").resolve(),(root/"previous").resolve()}
    for item in (root/"releases").glob("*"):
        if item.name.isdecimal() and item.is_dir() and not item.is_symlink() and item.resolve() not in keep:
            shutil.rmtree(item)
    sync_dir(root)

def recover(root,world):
    root=Path(root)
    j=read(root/"trial.json")
    if j:
        if read(root/"committed.json").get("build")==j["newBuild"]:
            commit(root,j)
        else:
            rollback(root,world)
    elif read(root/"software-state.json").get("phase") in (CHECKING,QUEUED,INSTALLING,TRIAL):
        state(root,phase=FAILED,error=4)

def software_config(env,home=None):
    """Provisioned trust anchor is outside replaceable release slots; never fetch it remotely."""
    home=Path.home() if home is None else Path(home)
    key=env.get("NEONOCEAN_SOFTWARE_PUBLIC_KEY",str(home/".config/neonocean/software-public.pem"))
    url=env.get("NEONOCEAN_SOFTWARE_URL",DEFAULT_SOFTWARE_URL)
    return (str(Path(key).expanduser().resolve()) if key else "",url)

def launch(root,ble):
    import fcntl
    root=Path(root).resolve()
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    base=Path(os.environ.get("XDG_DATA_HOME",Path.home()/".local/share"))/"neonocean"
    world=Path(os.environ.get("NEONOCEAN_WORLD_ROOT",str(base/"world")))
    env=os.environ.copy()
    key,url=software_config(env)
    env["NEONOCEAN_SOFTWARE_PUBLIC_KEY"]=key
    env["NEONOCEAN_SOFTWARE_URL"]=url
    env["NEONOCEAN_RELEASE_ROOT"]=str(root)
    env["NEONOCEAN_MANAGED_RELEASE"]="1"
    # Capability from the installed stable launcher, not the replaceable app.
    env["NEONOCEAN_LAUNCHER_WORLDSET"]="2"
    env["NEONOCEAN_LAUNCHER_TRIAL_CONFIG"]="1"
    env["NEONOCEAN_LAUNCHER_COGNITION_RESTORE"]="1"
    env["NEONOCEAN_LAUNCHER_SHARED_CODE_ONLY"]="1"
    env["NEONOCEAN_WORLD_ROOT"]=str(world)
    stopping=False
    child=None
    def stop(signum,frame):
        nonlocal stopping
        stopping=True
        if child is not None and child.poll() is None:
            child.terminate()
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    with (root/"bootstrap.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        recover(root,world)
        trial=None
        while not stopping:
            dest=(root/"current").resolve(strict=True)
            # A trial child can never acquire shared write authority, even if
            # its readiness later commits the release. A fresh boot is required.
            env.pop("NEONOCEAN_SHARED_STABLE_RUNTIME",None)
            if trial is None and not (root/"trial.json").exists():
                env["NEONOCEAN_SHARED_STABLE_RUNTIME"]="1"
            with tempfile.TemporaryDirectory(dir=root,prefix=".boot-") as tmp:
                ready=Path(tmp)/"ready"
                env["NEONOCEAN_LAUNCH_READY"]=str(ready)
                args=[sys.executable,"-m","deployment.supervisor"]+(["--ble"] if ble else [])
                child_env=env.copy()
                if trial:
                    for name in ("NEONOCEAN_SHARED_OBSERVATION","NEONOCEAN_SHARED_V2_OBSERVATION","NEONOCEAN_SHARED_V2_FRAME"):
                        child_env[name]="0"
                child=subprocess.Popen(args,cwd=dest,env=child_env,start_new_session=True)
                deadline=time.monotonic()+75
                committed_restart=False
                while child.poll() is None and not stopping:
                    if trial and ready.exists():
                        # The trial was launched without stable sharing authority.
                        # Restart only after durable release commit, never promote
                        # a running trial process in place or rerun activation.
                        child.terminate()
                        try: child.wait(timeout=30)
                        except subprocess.TimeoutExpired:
                            os.killpg(child.pid,signal.SIGKILL)
                            child.wait()
                        # Reap all descendants before validating the final shared
                        # head and publishing the durable commit marker.
                        try: os.killpg(child.pid,signal.SIGKILL)
                        except ProcessLookupError: pass
                        if not stopping:
                            try:
                                commit(root,trial,world)
                                trial=None
                                committed_restart=True
                            except Exception as exc:
                                print("NeonOcean trial commit rejected:",type(exc).__name__,str(exc)[:200],flush=True)
                                if read(root/"committed.json").get("build")==trial["newBuild"]:
                                    raise
                        break
                    if trial and time.monotonic()>deadline:
                        child.terminate()
                        try: child.wait(timeout=30)
                        except subprocess.TimeoutExpired:
                            os.killpg(child.pid,signal.SIGKILL)
                            child.wait()
                        break
                    time.sleep(.25)
                code=child.wait()
                # A crashed supervisor can leave a child in its process group. Stop it before touching saved data.
                try:
                    os.killpg(child.pid,signal.SIGKILL)
                except ProcessLookupError:
                    pass
            child=None
            if stopping:
                if trial: rollback(root,world)
                return 0
            if trial:
                rollback(root,world)
                trial=None
                continue
            if committed_restart:
                continue
            if code!=RESTART:
                return code if code>=0 else 1
            try:
                require(key and Path(key).is_file(),"release key missing")
                trial=activate(root,world,key,env)
            except Exception as exc:
                print("NeonOcean release rejected:",type(exc).__name__,str(exc)[:200],flush=True)
                if (root/"trial.json").exists():
                    rollback(root,world)
                else:
                    state(root,phase=FAILED,error=2)
                trial=None
        return 0

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",required=True)
    parser.add_argument("--ble",action="store_true")
    args=parser.parse_args()
    return launch(args.root,args.ble)

if __name__=="__main__":
    raise SystemExit(main())
