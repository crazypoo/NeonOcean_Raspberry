#!/usr/bin/env python3
"""Read-only dependency inventory. Plugin presence does not prove hardware encoding."""
import json
import shutil
import subprocess

ELEMENTS = ("videotestsrc", "appsrc", "queue", "videoconvert", "v4l2h264enc",
            "h264parse", "rtph264pay", "webrtcbin", "nicesrc", "dtlssrtpenc")

def probe():
    inspect = shutil.which("gst-inspect-1.0")
    elements = {}
    for name in ELEMENTS:
        if not inspect:
            elements[name] = False
            continue
        try:
            result = subprocess.run([inspect, name], stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=5, check=False)
            elements[name] = result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            elements[name] = False
    return {"gstInspectPresent": bool(inspect), "elements": elements,
            "requiredPluginsPresent": all(elements.values()),
            "hardwareEncodingVerified": False, "mediaPlaybackVerified": False}

if __name__ == "__main__":
    result = probe()
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(0 if result["requiredPluginsPresent"] else 1)
