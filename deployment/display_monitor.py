"""Passive, debounced connector monitoring; never changes kernel/display configuration."""
from .display_probe import inventory, session_outputs, spi_inventory
import re

class DisplayMonitor:
    def __init__(self, probe=inventory):
        self.probe = probe
        self.current = None
        self.candidate = None
        self.count = 0
        self.revision = 0

    def sample(self):
        records = self.probe()["connectors"]
        signature = tuple((r["connector"], r["status"], tuple(r["advertisedModes"]), r["edidSha256"]) for r in records)
        if signature != self.candidate:
            self.candidate = signature
            self.count = 1
        else:
            self.count = min(2, self.count + 1)
        if self.count >= 2 and signature != self.current:
            self.current = signature
            self.revision += 1
        stable = self.current
        connected = None
        if stable and any(r[1] == "connected" for r in stable):
            connected = True
        elif stable and all(r[1] == "disconnected" for r in stable):
            connected = False
        return {"version": 1, "revision": self.revision, "connected": connected,
                "settled": stable is not None and signature == stable,
                "connectorCount": len(stable or ())}

def session_summary(report):
    modes=[]
    for row in report.get("outputs",[])[:64]:
        mode=row.get("activeMode")
        if row.get("connected") is True and isinstance(mode,str) and re.fullmatch(r"[1-9]\d{0,4}x[1-9]\d{0,4}",mode):
            w,h=map(int,mode.split("x"))
            if max(w,h)<=16384: modes.append([w,h])
    return {"sessionAvailable":report.get("available") is True,"activeModes":modes[:8]}

class Handover:
    """Explicit HDMI-only opt-in; unknown/virtual/SPI reports never trigger handover."""
    def __init__(self):
        self.candidate=None
        self.samples=0

    def sample(self, headless, drm, session, spi):
        connectors=drm.get("connectors",[])
        if not connectors or any("-HDMI-" not in r.get("connector","") for r in connectors) or spi.get("spiDevices") or spi.get("panelRisk"):
            self.candidate=None; self.samples=0
            return None
        statuses=[r.get("status") for r in connectors]
        desired=None
        if all(s=="disconnected" for s in statuses) and session.get("available") is True and not any(r.get("activeMode") or r.get("connected") is not False for r in session.get("outputs",[])):
            desired=True
        elif any(s=="connected" for s in statuses) and session.get("available") is True and any(r.get("connected") is True and r.get("activeMode") for r in session.get("outputs",[])):
            desired=False
        if desired is None or desired==headless:
            self.candidate=None; self.samples=0
            return None
        if desired!=self.candidate:
            self.candidate=desired; self.samples=1
        else: self.samples+=1
        return desired if self.samples>=3 else None
