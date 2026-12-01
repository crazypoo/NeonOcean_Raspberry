"""Local-only, opt-in physical HDMI mode transaction. No root or driver changes.

A separate local confirmation is required; a compositor readback alone is not
physical visibility evidence. Supervisor retries pending rollback on later samples.
"""
import argparse
import fcntl
import json
import os
import re
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from services.neonpack import atomic_json
from .display_probe import inventory, session_outputs, spi_inventory

ROTATIONS={"x11":{"normal":"normal","90":"left","180":"inverted","270":"right"},
           "wayland":{"normal":"normal","90":"90","180":"180","270":"270"}}

def valid_mode(mode):
    return isinstance(mode,str) and re.fullmatch(r"[1-9]\d{0,4}x[1-9]\d{0,4}",mode) and max(map(int,mode.split("x")))<=3840

def valid_rate(rate):
    return isinstance(rate,str) and re.fullmatch(r"\d{1,3}(?:\.\d{1,6})?",rate) and 20<=float(rate)<=240

def valid_config(d):
    return isinstance(d,dict) and set(d)=={"backend","output","mode","rate","rotation","edid"} and isinstance(d["backend"],str) and d["backend"] in ROTATIONS and isinstance(d["output"],str) and re.fullmatch(r"HDMI(?:-A)?-\d+",d["output"]) and valid_mode(d["mode"]) and valid_rate(d["rate"]) and d["rotation"] in ROTATIONS[d["backend"]].values() and isinstance(d["edid"],str) and re.fullmatch(r"[0-9a-f]{64}",d["edid"])

class ModeTransaction:
    def __init__(self,root,env=None,clock=time.time,probe=None,drm=inventory,spi=spi_inventory,runner=subprocess.run):
        self.env=dict(os.environ if env is None else env)
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.path=self.root/"physical-display.json"
        self.clock=clock
        self.probe=probe or (lambda:session_outputs(self.env))
        self.drm=drm
        self.spi=spi
        self.runner=runner

    @contextmanager
    def lock(self):
        with (self.root/"physical-display.lock").open("a") as handle:
            fcntl.flock(handle,fcntl.LOCK_EX)
            yield

    def read(self):
        try:
            with self.path.open("rb") as stream: raw=stream.read(4097)
        except FileNotFoundError: return {}
        if len(raw)>4096: raise ValueError("oversized journal")
        d=json.loads(raw)
        if not isinstance(d,dict) or set(d)!={"confirmed","pending","deadline"} or not valid_config(d["confirmed"]) or (d["pending"] is not None and not valid_config(d["pending"])) or type(d["deadline"]) is not int:
            raise ValueError("invalid physical display journal")
        return d

    def guardian_ready(self):
        try:
            p=self.root/"physical-guardian.json"
            with p.open("rb") as stream: raw=stream.read(1025)
            if len(raw)>1024: return False
            d=json.loads(raw)
            if not isinstance(d,dict) or d.get("version")!=1 or type(d.get("pid")) is not int or d["pid"]<=0 or not 0<=self.clock()-p.stat().st_mtime<15: return False
            os.kill(d["pid"],0)
            return True
        except (OSError,ValueError,TypeError): return False

    def inspect(self):
        if self.env.get("NEONOCEAN_PHYSICAL_DISPLAY_CONTROL")!="1": raise ValueError("physical control disabled")
        panels=self.spi()
        if panels.get("spiDevices") or panels.get("panelRisk"): raise ValueError("SPI or legacy framebuffer inventory present; refusing physical changes")
        report=self.probe()
        connected=[r for r in report.get("outputs",[]) if r.get("connected") is True]
        drm=[r for r in self.drm().get("connectors",[]) if r.get("status")=="connected"]
        if not report.get("available") or report.get("backend") not in ROTATIONS or len(connected)!=1 or len(drm)!=1 or "-HDMI-" not in drm[0].get("connector","") or not drm[0].get("edidValid"):
            raise ValueError("requires exactly one active HDMI output with valid EDID")
        row=connected[0]
        current={"backend":report["backend"],"output":row.get("name"),"mode":row.get("activeMode"),"rate":row.get("activeRate"),"rotation":row.get("rotation"),"edid":drm[0].get("edidSha256")}
        if not valid_config(current): raise ValueError("unknown active mode or rotation")
        return current,row.get("modes",[])

    def apply(self,target):
        current,modes=self.inspect()
        if not valid_config(target) or any(current[k]!=target[k] for k in ("backend","output","edid")) or [target["mode"],target["rate"]] not in modes:
            raise ValueError("output identity or advertised mode changed")
        if current==target: return
        if target["backend"]=="x11":
            cmd=["xrandr","--output",target["output"],"--mode",target["mode"],"--rate",target["rate"],"--rotate",target["rotation"]]
        else:
            cmd=["wlr-randr","--output",target["output"],"--mode",target["mode"]+"@"+target["rate"]+"Hz","--transform",target["rotation"]]
        self.runner(cmd,env=self.env,timeout=4,check=True,capture_output=True)
        actual,_=self.inspect()
        if actual!=target: raise ValueError("physical output readback mismatch")

    def stage(self,mode,rate,rotation):
        with self.lock():
            old=self.read()
            if old.get("pending") is not None: raise ValueError("pending transaction; recover first")
            current,modes=self.inspect()
            target={**current,"mode":mode,"rate":rate,"rotation":ROTATIONS[current["backend"]].get(rotation)}
            if not valid_config(target) or [mode,rate] not in modes: raise ValueError("unsupported mode")
            if target==current: return False
            # Durable previous physical state before invoking the compositor.
            d={"confirmed":current,"pending":target,"deadline":int(self.clock())+20}
            atomic_json(self.path,d)
            try: self.apply(target)
            except (OSError,ValueError,subprocess.SubprocessError):
                try:
                    self.apply(current)
                    atomic_json(self.path,{"confirmed":current,"pending":None,"deadline":0})
                except (OSError,ValueError,subprocess.SubprocessError): pass
                raise
            return True

    def recover(self,force=False):
        with self.lock():
            d=self.read()
            if not d or d["pending"] is None: return False
            now=self.clock()
            if not force and d["deadline"]-21<=now<d["deadline"]: return False
            self.apply(d["confirmed"])
            atomic_json(self.path,{"confirmed":d["confirmed"],"pending":None,"deadline":0})
            return True

    def confirm(self):
        with self.lock():
            d=self.read()
            if not d or d["pending"] is None or not d["deadline"]-21<=self.clock()<d["deadline"]:
                raise ValueError("no live transaction")
            current,_=self.inspect()
            if current!=d["pending"]: raise ValueError("mode changed")
            atomic_json(self.path,{"confirmed":current,"pending":None,"deadline":0})

    def restore(self):
        with self.lock():
            d=self.read()
            if not d or d["pending"] is not None: return False
            current,_=self.inspect()
            target=d["confirmed"]
            if current==target: return False
            if any(current[k]!=target[k] for k in ("backend","output","edid")):
                raise ValueError("confirmed display identity changed")
            atomic_json(self.path,{"confirmed":current,"pending":target,"deadline":int(self.clock())+20})
            try:
                self.apply(target)
                atomic_json(self.path,{"confirmed":target,"pending":None,"deadline":0})
            except (OSError,ValueError,subprocess.SubprocessError):
                try:
                    self.apply(current)
                    atomic_json(self.path,{"confirmed":current,"pending":None,"deadline":0})
                except (OSError,ValueError,subprocess.SubprocessError): pass
                raise
            return True

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("inspect","stage","confirm","rollback","restore"))
    parser.add_argument("--mode")
    parser.add_argument("--rate")
    parser.add_argument("--rotation",choices=("normal","90","180","270"),default="normal")
    args=parser.parse_args()
    root=Path(os.environ.get("NEONOCEAN_GRAPHICS_ROOT",Path(os.environ.get("XDG_DATA_HOME",Path.home()/".local/share"))/"neonocean/graphics"))
    tx=ModeTransaction(root)
    if args.action=="inspect": print(json.dumps(tx.inspect()))
    elif args.action=="stage":
        # A separate guardian must already be enabled: do not stage from an
        # unattended shell unless the supervisor watchdog is available.
        if os.environ.get("NEONOCEAN_PHYSICAL_DISPLAY_CONTROL")!="1" or not tx.guardian_ready(): raise SystemExit("physical-display supervisor watchdog is not ready")
        if tx.stage(args.mode,args.rate,args.rotation):
            print("Confirm from another local terminal within 20 seconds; otherwise reverting.",flush=True)
            try:
                for _ in range(25):
                    time.sleep(1)
                    if tx.recover() or not tx.read().get("pending"): break
            finally: tx.recover(force=True)
    elif args.action=="confirm": tx.confirm()
    elif args.action=="rollback": tx.recover(force=True)
    else: tx.restore()

if __name__=="__main__": main()
