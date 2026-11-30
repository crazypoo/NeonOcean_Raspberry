#!/usr/bin/env python3
"""Finite real encode probe; does not start the aquarium or claim end-to-end playback."""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from services.liveview_capture import profile,encoder_caps
from services.liveview_h264 import default_level,minimum_level,parse_profile_level,valid_actual_level
from services.liveview_health import annexb_evidence

def probe(encoder,quality,*,realtime=True):
    if not realtime and encoder!="software":
        raise ValueError("fast preflight only allowed for software")
    w,h,fps,kbps=profile(quality,encoder)
    level=default_level(w,h,fps,kbps)
    floor=minimum_level(w,h,fps,kbps)
    enc,caps=encoder_caps(encoder,w,h,fps,kbps,level)
    result={"encoder":encoder,"width":w,"height":h,"fps":fps,"bitrateKbps":kbps,
            "requestedLevel":level,"minimumLevel":floor,
            "encoded":False,"hardwareEncodingVerified":False}
    binary=shutil.which("gst-launch-1.0")
    if not binary:
        result["reason"]="gst_launch_missing"
        return result
    with tempfile.TemporaryDirectory(prefix="neon-encode-probe-") as temp:
        output=Path(temp)/"probe.h264"
        count=24 if realtime else 12
        argv=[binary,"-q","videotestsrc",f"num-buffers={count}",f"is-live={'true' if realtime else 'false'}","pattern=ball","!",
              f"video/x-raw,width={w},height={h},framerate={fps}/1","!",
              "videoconvert","!","video/x-raw,format=I420","!"]
        argv+=shlex.split(enc)
        argv+=["!",caps,"!","h264parse","config-interval=-1","!",
               "video/x-h264,stream-format=byte-stream,alignment=au","!","filesink","sync=false",f"location={output}"]
        started=time.monotonic()
        try:
            env=dict(os.environ,GST_DEBUG="0")
            env.pop("GST_DEBUG_FILE",None)
            run=subprocess.run(argv,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env,timeout=20 if realtime else 5,check=False)
            result["elapsedMs"]=round((time.monotonic()-started)*1000)
            size=output.stat().st_size if output.exists() else 0
            result["outputBytes"]=size
            if run.returncode or not 0<size<=8*1024*1024:
                result["reason"]="encode_failed"
                result["exitCode"]=run.returncode
                return result
            raw=output.read_bytes()
            result.update(annexb_evidence(raw))
            try:
                actual=parse_profile_level(result.get("profileLevelId"))
            except ValueError:
                actual=None
            result["actualLevel"]=actual
            level_ok=valid_actual_level(actual,floor,level)
            result["encoded"]=result["encoded"] and level_ok
            result["hardwareEncodingVerified"]=encoder=="v4l2" and result["encoded"]
            result["reason"]=None if result["encoded"] else ("h264_level_mismatch" if not level_ok else "insufficient_continuous_constrained_baseline_output")
        except subprocess.TimeoutExpired:
            result["reason"]="encode_timeout"
        except OSError:
            result["reason"]="encode_io_error"
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--encoder",choices=("v4l2","software"),default="v4l2")
    parser.add_argument("--profile",choices=("low","standard"),default="standard")
    args=parser.parse_args()
    value=probe(args.encoder,args.profile)
    print(json.dumps(value,indent=2))
    raise SystemExit(0 if value["encoded"] else 1)
