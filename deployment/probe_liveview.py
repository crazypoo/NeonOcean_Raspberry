#!/usr/bin/env python3
"""Read-only media dependency inventory. Presence is not encoding verification."""
import json
import shutil
import subprocess
import sys

REQUIRED=("videotestsrc","appsrc","appsink","queue","videoconvert","x264enc",
          "h264parse","rtph264pay","webrtcbin","nicesrc","dtlssrtpenc")
OPTIONAL=("v4l2h264enc",)
ELEMENTS=REQUIRED+OPTIONAL

def probe():
    inspect=shutil.which("gst-inspect-1.0")
    launch=shutil.which("gst-launch-1.0")
    elements={}
    gi_ready=False
    try:
        import gi
        for name in ("Gst","GstSdp","GstWebRTC"):
            gi.require_version(name,"1.0")
        from gi.repository import Gst,GstSdp,GstWebRTC
        Gst.init(None)
        gi_ready=Gst.version()[:2]>=(1,20)
    except Exception:
        pass
    for name in ELEMENTS:
        elements[name]=False
        if inspect:
            try:
                result=subprocess.run([inspect,name],stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL,timeout=5,check=False)
                elements[name]=result.returncode==0
            except (OSError,subprocess.TimeoutExpired):
                pass
    required=all(elements[k] for k in REQUIRED)
    return {"gstInspectPresent":bool(inspect),"gstLaunchPresent":bool(launch),
            "giReady":gi_ready,"pythonExecutable":sys.executable,
            "elements":elements,"requiredPluginsPresent":required,
            "softwareReady":required and gi_ready and bool(launch),
            "v4l2FactoryPresent":elements["v4l2h264enc"],
            "hardwareEncodingVerified":False,"mediaPlaybackVerified":False}

if __name__=="__main__":
    result=probe()
    print(json.dumps(result,indent=2,sort_keys=True))
    raise SystemExit(0 if result["softwareReady"] else 1)
