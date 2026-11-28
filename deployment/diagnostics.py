"""Local diagnostics; never includes token, phone address or world identities."""
import json
import os
import platform
import shutil
from pathlib import Path

def collect():
    root=Path(os.environ.get("NEONOCEAN_WORLD_ROOT",Path.home()/".local/share/neonocean/world"))
    probe=root if root.exists() else Path.home()
    disk=shutil.disk_usage(probe)
    result={"architecture":platform.machine(),"os":platform.system(),"diskFreeBytes":disk.free,"loadAverage":list(os.getloadavg())}
    try:
        result["cpuTemperatureC"]=int(Path("/sys/class/thermal/thermal_zone0/temp").read_text())/1000
    except (OSError,ValueError):
        result["cpuTemperatureC"]=None
    try:
        lines=Path("/proc/meminfo").read_text().splitlines()
        result["memoryKiB"]={line.split(":")[0]:int(line.split()[1]) for line in lines if line.startswith(("MemTotal:","MemAvailable:"))}
    except (OSError,ValueError):
        pass
    if (root/"world.sqlite3").exists():
        from services.world_store import WorldStore
        try:
            store=WorldStore(root,readonly=True)
            try:
                snap=store.load()
                result["world"]={k:snap.get(k) for k in ("snapshotId","savedAt","recovered")}
            finally:
                store.close()
        except Exception as exc:
            result["worldError"]=type(exc).__name__
    return result
if __name__=="__main__":
    print(json.dumps(collect(),indent=2))
