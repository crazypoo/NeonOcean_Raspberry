"""Media-only resource budget. Never modify simulation or local graphics settings."""
import time
from pathlib import Path
from collections import deque
from statistics import median
from deployment.diagnostics import safe_health
from deployment.resource_budget import read_status

class MediaBudget:
    def __init__(self,runtime,clock=time.monotonic,reader=None):
        self.runtime=runtime
        self.clock=clock
        self.reader=reader or (lambda: safe_health(Path(runtime)/"health.json"))
        self.resource_reader=lambda: read_status(Path(runtime)/"resource-v1.json") if runtime else {}
        self.last=-10
        self.last_stamp=None
        self.baseline=deque(maxlen=15)
        self.cpu_previous=None
        self.cpu_percent=None
        self.health={}
        self.bad=0
        self.cool=0
        self.tier=0
        self.reason="normal"
        self.dropped_previous=None

    def _cpu(self):
        try:
            with open("/proc/stat") as f:
                fields=[int(v) for v in f.readline().split()[1:9]]
            total=sum(fields)
            idle=fields[3]+fields[4]
            prev=self.cpu_previous
            self.cpu_previous=(total,idle)
            if prev and total>prev[0]:
                self.cpu_percent=round(max(0,min(100,100*(1-(idle-prev[1])/(total-prev[0])))),1)
        except (OSError,ValueError,IndexError):
            self.cpu_percent=None

    def sample(self,active=False):
        now=self.clock()
        if now-self.last<2:
            return self.tier
        self.last=now
        self._cpu()
        if not self.runtime:
            return self.tier
        h=self.reader()
        self.health=h
        resource=self.resource_reader()
        if resource.get("state")=="CRITICAL":
            self.tier=2
            self.reason="resource_budget_critical"
            self.bad=self.cool=0
        elif resource.get("state") in ("CONSTRAINED","RECOVERING") and self.tier==0:
            self.tier=1
            self.reason="resource_budget_constrained"
        if not h or h.get("stale") is not False:
            if active:
                self.tier=2
                self.reason="health_stale"
                self.cool=0
            return self.tier
        stamp=h.get("timestamp")
        if stamp==self.last_stamp:
            return self.tier
        self.last_stamp=stamp
        fps=h.get("fps")
        dropped=h.get("droppedSimSeconds")
        debt=h.get("simDebtSeconds",0)
        delta=0
        if dropped is not None and self.dropped_previous is not None:
            delta=max(0,dropped-self.dropped_previous)
        self.dropped_previous=dropped
        temp=h.get("temperatureTenths",-32768)
        thermal=h.get("thermalLevel",0)
        memory=h.get("memoryLevel",0)
        available=h.get("memoryAvailableKiB")
        flags=int(h.get("throttled",0))
        # Current flags only; historical throttling is evidence, not a live fault.
        hard=thermal>0 or memory>0 or temp>=800 or bool(flags&0xF) or (available is not None and available<65536)
        base=median(self.baseline) if self.baseline else None
        soft=(temp>=740 or (self.cpu_percent is not None and self.cpu_percent>=90)
              or (available is not None and available<131072)
              or (active and base is not None and fps is not None and fps<base*.9)
              or (active and (delta>.05 or debt>.2)))
        if hard:
            self.tier=2
            self.reason="thermal_or_memory_pressure"
            self.bad=self.cool=0
        elif soft:
            self.bad+=1
            self.cool=0
            if self.bad>=3 and self.tier==0:
                self.tier=1
                self.reason="media_budget_reduced"
        else:
            self.bad=0
            self.cool+=1
            # Avoid thermal oscillation. Require eight distinct cool health samples.
            if self.cool>=8 and (temp<700 or temp==-32768):
                self.tier=0
                self.reason="normal"
            if not active and self.tier==0 and fps is not None and fps>0:
                self.baseline.append(fps)
        return self.tier

    def snapshot(self):
        h=self.health
        keys=("fps","drawCpuMs","simFrameMs","tickMs","memoryBytes","memoryAvailableKiB",
              "temperatureTenths","thermalLevel","memoryLevel","throttled","simDebtSeconds",
              "droppedSimSeconds","completedSimSteps","sampleAgeSeconds")
        out={k:h[k] for k in keys if k in h}
        out.update(tier=self.tier,reason=self.reason,hostCpuPercent=self.cpu_percent,
                   baselineFps=round(median(self.baseline),2) if self.baseline else None,
                   healthStale=h.get("stale") is not False)
        return out

def reduced_fps(width,fps):
    return min(fps,3 if width==320 else 5)
