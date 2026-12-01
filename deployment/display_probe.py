"""Read-only Linux DRM connector inventory; advertised modes are not active modes."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

def read_bounded(path, limit):
    try:
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        return data if len(data) <= limit else b""
    except OSError:
        return b""

def inventory(root=Path("/sys/class/drm")):
    records = []
    for path in sorted(Path(root).glob("card*-*")):
        if not re.fullmatch(r"card\d+-.+", path.name):
            continue
        status = read_bounded(path / "status", 64).decode("ascii", "replace").strip()
        if status not in ("connected", "disconnected", "unknown"):
            continue
        modes = read_bounded(path / "modes", 4096).decode("ascii", "replace").splitlines()
        modes = list(dict.fromkeys(m for m in modes if re.fullmatch(r"[1-9]\d{0,4}x[1-9]\d{0,4}", m)))[:64]
        edid = read_bounded(path / "edid", 32768)
        valid = (len(edid) >= 128 and len(edid) % 128 == 0
                 and edid[:8] == bytes.fromhex("00ffffffffffff00")
                 and len(edid) == 128 * (1 + edid[126])
                 and all(sum(edid[i:i+128]) % 256 == 0 for i in range(0, len(edid), 128)))
        records.append({"connector": path.name, "status": status, "advertisedModes": modes,
                        "edidValid": valid, "edidSha256": hashlib.sha256(edid).hexdigest() if valid else None,
                        "activeMode": None})
    return {"version": 1, "source": "linux-drm-sysfs", "session": os.environ.get("XDG_SESSION_TYPE", ""),
            "connectors": records}

def parse_xrandr(text):
    records=[]
    current=None
    for line in text.splitlines():
        m=re.match(r"^(\S+)\s+(connected|disconnected)\b(.*)$",line)
        if m:
            suffix=m[3].split(" (",1)[0]
            geometry=re.search(r"\b\d+x\d+\+\d+\+\d+(?:\s+(normal|left|right|inverted))?\s*$",suffix)
            current={"name":m[1],"connected":m[2]=="connected","activeMode":None,"rotation":(geometry[1] or "normal") if geometry else None,"modes":[],"activeRate":None}
            records.append(current)
        elif current and current["connected"]:
            mode=re.match(r"^\s+(\d{1,5}x\d{1,5})\s+(.+)$",line)
            if mode:
                for token in mode[2].split():
                    rate=re.fullmatch(r"(\d{1,3}(?:\.\d{1,6})?)([*+]*)",token)
                    if not rate: continue
                    current["modes"].append([mode[1],rate[1]])
                    if "*" in rate[2]:
                        current["activeMode"]=mode[1]
                        current["activeRate"]=rate[1]
    return records

def parse_wlr(text):
    data=json.loads(text)
    if not isinstance(data,list): raise ValueError("unexpected Wayland output schema")
    records=[]
    for output in data[:64]:
        if not isinstance(output,dict) or not isinstance(output.get("name"),str): continue
        mode=None
        rate=None
        advertised=[]
        modes=output.get("modes",[])
        for entry in modes if isinstance(modes,list) else []:
            if not isinstance(entry,dict): continue
            w,h,hz=entry.get("width"),entry.get("height"),entry.get("refresh")
            if type(w) is int and type(h) is int and 0<w<=16384 and 0<h<=16384 and type(hz) in (int,float) and 1<=hz<=1000:
                pair=[f"{w}x{h}",str(hz)]
                advertised.append(pair)
                if entry.get("current") is True: mode,rate=pair
            elif entry.get("current") is True and type(w) is int and type(h) is int and 0<w<=16384 and 0<h<=16384:
                mode=f"{w}x{h}"
        records.append({"name":output["name"],"connected":output.get("enabled") is True,"activeMode":mode,"activeRate":rate,"rotation":output.get("transform"),"modes":advertised})
    return records

def session_outputs(env=None, runner=subprocess.run):
    env=dict(os.environ if env is None else env)
    kind=env.get("XDG_SESSION_TYPE","").lower()
    if kind=="wayland" and env.get("WAYLAND_DISPLAY"):
        binary,args,parse="wlr-randr",["--json"],parse_wlr
    elif kind=="x11" and env.get("DISPLAY"):
        binary,args,parse="xrandr",["--query"],parse_xrandr
    else: return {"backend":"unknown","outputs":[],"available":False}
    if not shutil.which(binary,path=env.get("PATH")):
        return {"backend":kind,"outputs":[],"available":False}
    try:
        result=runner([binary,*args],env=env,capture_output=True,text=True,timeout=1.5,check=True)
        if len(result.stdout)>262144: raise ValueError("oversized mode inventory")
        return {"backend":kind,"outputs":parse(result.stdout),"available":True}
    except (OSError,ValueError,subprocess.SubprocessError):
        return {"backend":kind,"outputs":[],"available":False}

def spi_inventory(root=Path("/sys/bus/spi/devices"), graphics=Path("/sys/class/graphics")):
    # Read-only evidence. Generic SPI devices are not assumed to be displays.
    devices=[]
    for p in sorted(Path(root).glob("spi*"))[:64]:
        try:
            driver=(p/"driver").resolve(strict=True).name
        except OSError:
            driver=None
        devices.append({"device":p.name,"driver":driver})
    frames=[]
    for p in sorted(Path(graphics).glob("fb[0-9]*"))[:16]:
        name=read_bounded(p/"name",128).decode("utf-8","replace").strip()
        size=read_bounded(p/"virtual_size",64).decode("ascii","replace").strip()
        def number(field,allowed):
            value=read_bounded(p/field,64).decode("ascii","replace").strip()
            return int(value) if value.isdecimal() and int(value) in allowed else None
        frames.append({"device":p.name,"name":name,"virtualSize":size if re.fullmatch(r"\d{1,5},\d{1,5}",size) else None,
                       "bitsPerPixel":number("bits_per_pixel",{8,16,18,24,32}),"rotation":number("rotate",{0,1,2,3})})
    # Unknown or legacy framebuffer drivers are not assumed safe to rotate or suspend.
    risk=bool(devices) or any(not re.search(r"vc4|drm|simple|efi",r["name"],re.I) for r in frames)
    return {"spiDevices":devices,"framebuffers":frames,"panelRisk":risk,"driverChanges":False}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sysfs", type=Path, default=Path("/sys/class/drm"))
    args = parser.parse_args()
    result=inventory(args.sysfs)
    result["sessionOutputs"]=session_outputs()
    result["spi"]=spi_inventory()
    print(json.dumps(result, sort_keys=True))
