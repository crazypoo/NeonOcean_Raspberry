"""Bounded authenticated world-list observation readback. Never export raw health."""
import json
import math
import os
import time
from pathlib import Path

def read_observation(manifest,runtime=None,now=None):
    if manifest.get("pending") or (manifest.get("last") or {}).get("state")=="activating":
        return None
    runtime=runtime or os.getenv("NEONOCEAN_RUNTIME_DIR")
    if not runtime: return None
    scope={"worldId":manifest["active"],"worldEpoch":manifest.get("activationEpoch",manifest["revision"])}
    try:
        with (Path(runtime)/"health.json").open("rb") as stream: raw=stream.read(65537)
        if len(raw)>65536: return None
        health=json.loads(raw)
        if not isinstance(health,dict) or health.get("worldScope")!=scope: return None
        stamp=health.get("timestamp")
        if type(stamp) not in (int,float) or not math.isfinite(stamp) or not 0<=(time.time() if now is None else now)-stamp<=5: return None
        obs=health.get("observation")
        if not isinstance(obs,dict): return None
        rev=obs.get("revision")
        if type(rev) is not int or not 0<=rev<2147483647: return None
        if any(type(obs.get(k)) not in (int,float) or not math.isfinite(obs[k]) for k in ("centerX","centerY","zoom")): return None
        if not 0<=obs["centerX"]<=1280 or not 0<=obs["centerY"]<=720 or not 1<=obs["zoom"]<=4: return None
        display=health.get("displayV1",{})
        if not isinstance(display,dict) or type(display.get("headless")) is not bool: return None
        headless=display["headless"]
        ready=not headless and display.get("renderSuspended") is not True and health.get("frameWorldScope")==scope
        result={"version":1,**scope,"revision":rev,"frameReady":ready,"headless":headless,"centerX":obs["centerX"],"centerY":obs["centerY"],"zoom":obs["zoom"]}
        # Optional additive readback. Reject malformed summaries rather than
        # leaking raw renderer/target identity data. Old renderers remain valid.
        overview=obs.get("overview")
        if overview is not None:
            if not isinstance(overview,dict): return None
            mode,status=overview.get("mode"),overview.get("targetStatus")
            visible,total=overview.get("visibleCount"),overview.get("totalCount")
            if mode not in ("manual","follow","auto") or status not in ("idle","tracking","waiting","dead","unavailable"): return None
            if (mode=="manual" and status not in ("idle","dead","unavailable")) or (mode=="follow" and status!="tracking") or (mode=="auto" and status not in ("tracking","waiting")): return None
            if type(visible) is not int or type(total) is not int or not 0<=visible<=total<=1000: return None
            result["overview"]={"mode":mode,"targetStatus":status,"visibleCount":visible,"totalCount":total}
        return result
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return None
