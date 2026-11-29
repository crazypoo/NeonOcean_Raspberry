"""Linux memory pressure policy; no process killing, swap changes or world mutation."""
from pathlib import Path

def read_meminfo(text=None):
    if text is None:
        try: text=Path("/proc/meminfo").read_text()
        except OSError: return {}
    values={}
    for line in text.splitlines():
        fields=line.split()
        if len(fields)>=2 and fields[0] in ("MemTotal:","MemAvailable:","SwapTotal:","SwapFree:"):
            try: values[fields[0][:-1]]=max(0,int(fields[1]))
            except ValueError: pass
    return values

class MemoryPressure:
    def __init__(self):
        self.level=0
        self.recovery=0

    def sample(self, text=None):
        info=read_meminfo(text)
        total=info.get("MemTotal",0)
        available=info.get("MemAvailable")
        if total>0 and available is not None:
            critical=max(64*1024,total*0.06)
            warning=max(128*1024,total*0.12)
            target=2 if available<critical else 1 if available<warning else 0
            if target>self.level:
                self.level=target
                self.recovery=0
            elif target<self.level and available>=max(192*1024,total*0.18):
                self.recovery+=1
                if self.recovery>=15: # 30 seconds at supervisor cadence
                    self.level=target
                    self.recovery=0
            else:
                self.recovery=0
        return {"level":self.level,"totalKiB":total,"availableKiB":available if available is not None else -1,
                "swapUsedKiB":max(0,info.get("SwapTotal",0)-info.get("SwapFree",0))}
