"""Bounded local hardware evidence collector, not an automatic acceptance verdict.

Run on the Pi with the aquarium running and NEONOCEAN_RUNTIME_DIR set.
The output is exclusive-create JSONL; use an external meter for power.
"""
import argparse
import json
import os
import platform
import time
from pathlib import Path
from deployment.diagnostics import collect

def read_model():
    try:
        model=Path("/proc/device-tree/model").read_bytes()[:128].rstrip(b"\0").decode("ascii")
        return model if model.startswith("Raspberry Pi ") else "unknown"
    except (OSError,UnicodeError):
        return "unknown"

def sd_sectors():
    try:
        fields=Path("/sys/block/mmcblk0/stat").read_text().split()
        return int(fields[6])
    except (OSError,ValueError,IndexError):
        return None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--hours",type=float,required=True)
    p.add_argument("--interval",type=int,default=60)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    if not 0<args.hours<=168 or not 60<=args.interval<=3600:
        p.error("hours must be >0 and <=168; interval 60..3600")
    if not os.environ.get("NEONOCEAN_RUNTIME_DIR"):
        p.error("set NEONOCEAN_RUNTIME_DIR to active aquarium runtime")
    start=time.monotonic()
    deadline=start+args.hours*3600
    # Record the terminal sample at the requested duration even when the
    # sampling interval is not an exact divisor; do not claim a full soak early.
    next_sample=start
    with args.output.open("x",encoding="utf-8") as f:
        while True:
            now=time.monotonic()
            if now<next_sample:
                time.sleep(next_sample-now)
                continue
            row=collect()
            row.update({"elapsedSeconds":round(now-start,3),"boardModel":read_model(),"kernel":platform.release(),
                        "sdWrittenSectors":sd_sectors(),"physicalPowerWatts":None})
            row.pop("world",None)
            f.write(json.dumps(row,allow_nan=False,separators=(",",":"))+"\n")
            f.flush()
            if now>=deadline:
                break
            next_sample=min(deadline,next_sample+args.interval)
            if next_sample<=now:
                next_sample=min(deadline,now+args.interval)
    print("Collection finished; evaluate gaps, metrics and hardware acceptance separately.")
if __name__=="__main__":
    main()
