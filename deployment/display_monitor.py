"""Passive, debounced connector monitoring; never changes kernel/display configuration."""
from .display_probe import inventory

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
