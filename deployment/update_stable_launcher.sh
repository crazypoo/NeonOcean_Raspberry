#!/usr/bin/env bash
# Explicit local maintenance only; never execute an unverified remote download.
set -euo pipefail
cd "$(dirname "$0")/.."
root="${NEONOCEAN_RELEASE_ROOT:-$HOME/.local/share/neonocean-release}"
mkdir -p "$root"
python3 - "$root" deployment/software_release.py <<'PY'
import fcntl,os,sys,tempfile,time
from pathlib import Path
root,source=Path(sys.argv[1]).resolve(),Path(sys.argv[2])
data=source.read_bytes()
compile(data,str(source),"exec")
with (root/"bootstrap.lock").open("a") as lock:
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Stop NeonOcean user services before updating the stable launcher.")
    if (root/"trial.json").exists():
        raise SystemExit("Unresolved software trial; recover it with the existing launcher first.")
    def publish(path,raw):
        fd,tmp=tempfile.mkstemp(dir=root,prefix=".launcher-")
        try:
            with os.fdopen(fd,"wb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp,0o644)
            os.replace(tmp,path)
            dfd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            try: os.fsync(dfd)
            finally: os.close(dfd)
        finally:
            Path(tmp).unlink(missing_ok=True)
    target=root/"bootstrap.py"
    if target.is_symlink():
        raise SystemExit("Refusing to replace symlinked stable launcher.")
    if target.is_file() and target.read_bytes()!=data:
        publish(root/("bootstrap-before-"+str(time.time_ns())+".py"),target.read_bytes())
    publish(target,data)
    print("Stable launcher installed:",target)
PY
