"""Local diagnostics; never includes token, phone address or world identities."""
import json
import math
import hashlib
import time
import os
import platform
import shutil
import sqlite3
from pathlib import Path

# Only scalar telemetry is exported, never raw health, identifiers, paths,
# credentials, user names or arbitrary strings.
HEALTH_NUMERIC=("fps","population","memoryBytes","memoryAvailableKiB","memoryTotalKiB","memorySwapUsedKiB","temperatureTenths","thermalLevel","memoryLevel","resourceLevel","throttled","lifeClock","tickMs","ecologyMs","lifeMs","drawCpuMs","simFrameMs","saveDurationMs","saveErrors","droppedSimSeconds","droppedFrameSeconds","droppedWorkerSeconds","uninitializedSeconds","completedSimSteps","simDebtSeconds","internalScale","atlasPages","spriteCache","drawCalls","savedAt","nativeBatchCalls","nativeScalarCalls","saveCaptureMs","saveJsonWriteMs","saveStoreInvokeMs","omittedVisualEvents","snapshotPublishMs","cacheBuildMs")
def safe_display(value):
    if not isinstance(value,dict) or value.get("version")!=1:
        return {}
    result={"version":1}
    for key in ("world","render","reportedScreen","window"):
        pair=value.get(key)
        if isinstance(pair,list) and len(pair)==2 and all(type(n) is int and 0<n<=16384 for n in pair):
            result[key]=pair
    if value.get("backend") in ("headless","X11","Wayland","x11","wayland"):
        result["backend"]=value["backend"]
    if value.get("aspectPolicy")=="fit":
        result["aspectPolicy"]="fit"
    for key in ("headless","connected","settled","sessionAvailable","renderSuspended"):
        if type(value.get(key)) is bool:
            result[key]=value[key]
    for key in ("dpi","revision","connectorCount"):
        n=value.get(key)
        if type(n) is int and 0<=n<=2147483647:
            result[key]=n
    modes=value.get("activeModes")
    if isinstance(modes,list):
        result["activeModes"]=[p for p in modes[:8] if isinstance(p,list) and len(p)==2 and all(type(n) is int and 0<n<=16384 for n in p)]
    return result

def safe_health(path,now=None):
    try:
        with Path(path).open("rb") as f:
            raw=f.read(65537)
        if len(raw)>65536: return {}
        value=json.loads(raw)
        if not isinstance(value,dict): return {}
        stamp=value.get("timestamp")
        now=time.time() if now is None else now
        if type(stamp) not in (int,float) or not math.isfinite(stamp): return {}
        age=now-stamp
        if not 0<=age<=10: return {"stale":True}
        result={key:value[key] for key in HEALTH_NUMERIC if key in value and type(value[key]) in (int,float) and math.isfinite(value[key])}
        for key in ("indexedNeighborsEnabled","indexedNeighborsUsed"):
            if type(value.get(key)) is bool:
                result[key]=value[key]
        frame=value.get("frameStats")
        if isinstance(frame,dict):
            for key in ("samples","p50Ms","p95Ms","p99Ms","maxMs"):
                n=frame.get(key)
                if type(n) in (int,float) and math.isfinite(n) and n>=0:
                    result["frame"+key[0].upper()+key[1:]]=n
        flags=value.get("throttled")
        if type(flags) is int and flags>=0:
            result["currentThrottleFlags"]=flags&15
            result["historicalThrottleFlags"]=(flags>>16)&15
        display=safe_display(value.get("displayV1"))
        if display:
            result["displayV1"]=display
        result["stale"]=False
        result["timestamp"]=stamp
        if value.get("quality") in ("low","medium","high"):
            result["quality"]=value["quality"]
        result["sampleAgeSeconds"]=age
        return result
    except (OSError,ValueError,TypeError,OverflowError):
        return {}

def fingerprints():
    data=Path(__file__).resolve().parents[1]/"godot"/"data"
    result={}
    for name in ("food_web_v1.json","species_education_v1.json","life_model_audit_v1.json"):
        try:
            with (data/name).open("rb") as f:
                raw=f.read(1048577)
            if len(raw)<=1048576: result[name]=hashlib.sha256(raw).hexdigest()
        except OSError:
            pass
    return result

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
    result["resourceFingerprints"]=fingerprints()
    runtime=os.environ.get("NEONOCEAN_RUNTIME_DIR")
    if runtime:
        result["performance"]=safe_health(Path(runtime)/"health.json")
        # Resource status is a bounded scalar projection.  It deliberately
        # excludes the runtime path, process command lines and world IDs.
        from .resource_budget import read_status
        status=read_status(Path(runtime)/"resource-v1.json")
        if status:
            result["resource"]=status
    # Science automation is a bounded sidecar projection.  Keep its status
    # visible so an empty source list can be distinguished from offline,
    # policy-blocked or resource-deferred acquisition without exposing
    # records, URLs, identities or transport credentials.
    try:
        from services.science_auto import ScienceAuto
        science_root=Path(os.environ.get("NEONOCEAN_WORLD_ROOT",Path.home()/".local/share/neonocean/world"))
        science=ScienceAuto(science_root).status(result.get("resource"))
        result["scienceAuto"]={key:science[key] for key in (
            "configuredSources","registeredSources","healthySources","dueSources","lastFetchSuccess",
            "nextAttempt","eligibleRecords","quarantinedRecords","knowledgeRevisions","candidateCount",
            "knowledgeRevision","packSequence","approvedCandidates","activeCandidates","syncState","deferReason","lastErrorCode","paused",
        ) if key in science}
    except (OSError,ValueError,TypeError,sqlite3.Error):
        result["scienceAuto"]={"available":False,"deferReason":"unavailable"}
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
