"""Read supervised renderer performance from SSH without accessing display or pairing data."""
import json
import os
import time
from pathlib import Path

def collect():
    roots={Path("/tmp"),Path("/run/user")/str(os.getuid())}
    if os.getenv("XDG_RUNTIME_DIR"):
        roots.add(Path(os.environ["XDG_RUNTIME_DIR"]))
    rows=[]
    for root in roots:
        for path in root.glob("neonocean-*/health.json"):
            try:
                stat=path.stat()
                if stat.st_uid!=os.getuid() or stat.st_size>8192:
                    continue
                data=json.loads(path.read_text())
                if not isinstance(data,dict):
                    continue
                data["healthAgeSeconds"]=round(max(0,time.time()-stat.st_mtime),1)
                rows.append(data)
            except (OSError,ValueError):
                continue
    return sorted(rows,key=lambda row:row["healthAgeSeconds"])

if __name__=="__main__":
    print(json.dumps(collect(),indent=2))
