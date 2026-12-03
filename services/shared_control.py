"""Local owner pause latch for supervisor-managed observation only.
Cannot enable an unprovisioned service or authorize ecological writes.
"""
import fcntl
import json
import os
import stat
import tempfile
from pathlib import Path

NAME="shared-control-v1.json"
MAX_REVISION=2147483646

def managed_runtime_allowed(env):
    """Committed stable launch only; old launchers and OTA trials fail closed."""
    managed=env.get("NEONOCEAN_MANAGED_RELEASE")=="1"
    release=env.get("NEONOCEAN_RELEASE_ROOT")
    if not managed and not release: return True
    if not managed or not release or env.get("NEONOCEAN_SHARED_STABLE_RUNTIME")!="1":
        return False
    root=Path(release)
    if not root.is_absolute() or not root.is_dir(): return False
    try:
        (root/"trial.json").lstat()
    except FileNotFoundError: return True
    except OSError: return False
    return False

def configure_runtime(env,authority):
    """Defaults never create enrollment, certificates or sharing policy."""
    # This flag is derived only from the verified active authority; do not
    # inherit an old renderer or manually supplied observation exception.
    env.pop("NEONOCEAN_SHARED_SETTLED_OBSERVATION",None)
    if not managed_runtime_allowed(env):
        # A stale or externally provided explicit flag must not start even
        # observation during a managed trial or through an obsolete launcher.
        for flag in ("NEONOCEAN_SHARED_OBSERVATION","NEONOCEAN_SHARED_V2_OBSERVATION","NEONOCEAN_SHARED_V2_FRAME"):
            if env.get(flag)=="1": env[flag]="0"
        return
    if env.get("NEONOCEAN_SHARED_OBSERVATION")=="0":
        # Explicit global sharing opt-out also disables ecological delivery.
        env["NEONOCEAN_SHARED_V2_OBSERVATION"]="0"
        env["NEONOCEAN_SHARED_V2_FRAME"]="0"
        return
    if env.get("NEONOCEAN_SHARED_POLICY"):
        env.setdefault("NEONOCEAN_SHARED_OBSERVATION","1")
    if authority and authority.get("kind") in ("birth_independent_release","resource_independent_release"):
        if env.get("NEONOCEAN_SHARED_POLICY") and env.get("NEONOCEAN_SHARED_OBSERVATION")=="1":
            env["NEONOCEAN_SHARED_SETTLED_OBSERVATION"]="1"
        # A terminal permit is never a resident-frame write authority.
        env["NEONOCEAN_SHARED_V2_OBSERVATION"]="0"
        env["NEONOCEAN_SHARED_V2_FRAME"]="0"
        return
    if not authority or authority.get("kind")!="resident_escrow_v2": return
    if env.get("NEONOCEAN_SHARED_POLICY"):
        env.setdefault("NEONOCEAN_SHARED_V2_OBSERVATION","1")
    if env.get("NEONOCEAN_SHARED_V2_FRAME_CONFIG") and (env.get("NEONOCEAN_SHARED_POLICY") or not env.get("NEONOCEAN_RELEASE_ROOT")):
        env.setdefault("NEONOCEAN_SHARED_V2_FRAME","1")

def configured(env):
    # Recheck the stable-launch boundary at the owner command/status entry,
    # even if a caller inherited explicit flags before configure_runtime ran.
    return (managed_runtime_allowed(env) and env.get("NEONOCEAN_SHARED_OBSERVATION")=="1"
            and bool(env.get("NEONOCEAN_SHARED_POLICY")) and bool(env.get("NEONOCEAN_WORLD_MASTER")))

def read(master):
    path=Path(master)/NAME
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError:
        return {"version":1,"paused":False,"revision":0}
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>512:
            raise ValueError("shared control file")
        raw=f.read(513)
    def pairs(items):
        result={}
        for k,v in items:
            if k in result: raise ValueError("shared duplicate control key")
            result[k]=v
        return result
    value=json.loads(raw,object_pairs_hook=pairs)
    if len(raw)>512 or not isinstance(value,dict) or set(value)!={"version","paused","revision"} or type(value["version"]) is not int or value["version"]!=1 or type(value["paused"]) is not bool or type(value["revision"]) is not int or not 0<=value["revision"]<=MAX_REVISION:
        raise ValueError("shared control schema")
    return value

def allowed(master):
    try: return not read(master)["paused"]
    except (OSError,ValueError,TypeError,RecursionError): return False

def revision_allowed(master,opening):
    """A pause/resume cycle revokes the original worker authority, even if now enabled."""
    try: return not opening["paused"] and read(master)==opening
    except (OSError,ValueError,TypeError,KeyError,RecursionError): return False

from contextlib import contextmanager

@contextmanager
def transaction_admission(master,policy_path=None):
    """Serialize a local commit against owner pause and trust-policy edits.

    Busy/corrupt state fails closed before any world mutation. Neither lock
    is held during network IO or detached candidate planning.
    """
    fd=policy_fd=None
    admitted=False
    def valid_lock(handle):
        st=os.fstat(handle)
        return stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o077 and st.st_nlink==1
    try:
        fd=os.open(Path(master)/".shared-control.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        if valid_lock(fd):
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if policy_path:
                # Same file as the supported trust-policy CAS editor.
                policy_fd=os.open(Path(policy_path).parent/".shared-trust-edit.lock",
                    os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
                if valid_lock(policy_fd):
                    fcntl.flock(policy_fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
                    admitted=allowed(master)
            else: admitted=allowed(master)
    except OSError:
        pass
    try:
        yield admitted
    finally:
        if policy_fd is not None: os.close(policy_fd)
        if fd is not None: os.close(fd)

def command(master,cmd,scope,owner,env):
    if not isinstance(owner,str) or not owner or not configured(env):
        raise ValueError("shared owner control unavailable")
    base={"op","worldId","worldEpoch"}
    if not isinstance(cmd,dict) or cmd.get("op")!="shared_control_v1" or set(cmd) not in (base,base|{"paused","revision"}) or any(type(cmd.get(k)) is not type(v) or cmd[k]!=v for k,v in scope.items()):
        raise ValueError("shared control scope")
    root=Path(master)
    if set(cmd)==base: return {**read(root),**scope,"ecologyWrites":False}
    if type(cmd["paused"]) is not bool or type(cmd["revision"]) is not int or not 0<=cmd["revision"]<=MAX_REVISION:
        raise ValueError("shared control request")
    fd=os.open(root/".shared-control.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError("shared control lock")
        fcntl.flock(fd,fcntl.LOCK_EX)
        current=read(root)
        if current["revision"]!=cmd["revision"]:
            raise ValueError("shared control revision changed")
        if current["paused"]!=cmd["paused"]:
            if current["revision"]>=MAX_REVISION: raise ValueError("shared control revision exhausted")
            current={"version":1,"paused":cmd["paused"],"revision":current["revision"]+1}
            tmpfd,tmp=tempfile.mkstemp(prefix=".shared-control-",dir=root)
            try:
                with os.fdopen(tmpfd,"w") as f:
                    json.dump(current,f,separators=(",",":"));f.flush();os.fsync(f.fileno())
                os.replace(tmp,root/NAME)
                dirfd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
                try: os.fsync(dirfd)
                finally: os.close(dirfd)
            finally:
                if os.path.exists(tmp): os.unlink(tmp)
        return {**current,**scope,"ecologyWrites":False}
    finally: os.close(fd)
