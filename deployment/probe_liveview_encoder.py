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
from services.liveview_capture import profile,encoder_description
from services.liveview_health import annexb_evidence

def probe(encoder,quality):
    w,h,fps,kbps=profile(quality,encoder)
    result={"encoder":encoder,"width":w,"height":h,"fps":fps,"bitrateKbps":kbps,
            "encoded":False,"hardwareEncodingVerified":False}
    binary=shutil.which("gst-launch-1.0")
    if not binary:
        result["reason"]="gst_launch_missing"
        return result
    with tempfile.TemporaryDirectory(prefix="neon-encode-probe-") as temp:
        output=Path(temp)/"probe.h264"
        argv=[binary,"-q","videotestsrc","num-buffers=24","is-live=true","pattern=ball","!",
              f"video/x-raw,width={w},height={h},framerate={fps}/1","!",
              "videoconvert","!","video/x-raw,format=I420","!"]
        argv+=shlex.split(encoder_description(encoder,fps,kbps))
        argv+=["!","video/x-h264,profile=constrained-baseline","!","h264parse","config-interval=-1","!",
               "video/x-h264,stream-format=byte-stream,alignment=au","!","filesink",f"location={output}"]
        started=time.monotonic()
        try:
            env=dict(os.environ,GST_DEBUG="0")
            env.pop("GST_DEBUG_FILE",None)
            run=subprocess.run(argv,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env,timeout=20,check=False)
            result["elapsedMs"]=round((time.monotonic()-started)*1000)
            size=output.stat().st_size if output.exists() else 0
            result["outputBytes"]=size
            if run.returncode or not 0<size<=8*1024*1024:
                result["reason"]="encode_failed"
                result["exitCode"]=run.returncode
                return result
            raw=output.read_bytes()
            result.update(annexb_evidence(raw))
            result["hardwareEncodingVerified"]=encoder=="v4l2" and result["encoded"]
            result["reason"]=None if result["encoded"] else "insufficient_continuous_constrained_baseline_output"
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
