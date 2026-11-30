"""Request media teardown only. Never kill/restart a driver or change world files."""
import argparse
import os
from pathlib import Path
import stat

def request(runtime):
    root=Path(runtime).resolve(strict=True)
    st=root.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
        raise ValueError("runtime must be a private directory owned by the current service user")
    if not (root/"health.json").is_file():
        raise ValueError("runtime health file missing")
    fd=os.open(root/"liveview-reset",os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_WRONLY,0o600)
    os.close(fd)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--runtime",required=True)
    args=p.parse_args()
    try:
        request(args.runtime)
    except (ValueError,OSError) as exc:
        p.error(str(exc))
    print("Media reset requested; confirm LIVEVIEW media reset complete in service log.")
