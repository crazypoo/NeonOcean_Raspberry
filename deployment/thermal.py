"""Read-only thermal telemetry. No firmware settings or clocks are modified."""
import subprocess
from pathlib import Path
class Thermal:
    def __init__(self):
        self.level=0
        self.cool=0
    def sample(self,temp,flags):
        # Current thermal cap/throttle bits only. Historical bits are diagnostics.
        target=2 if temp is not None and temp>=80 or flags&8 else 1 if temp is not None and temp>=75 or flags&4 else 0
        if target>self.level:
            self.level=target
            self.cool=0
        elif target<self.level and temp is not None and temp<=(72 if self.level==2 else 68) and not flags&12:
            self.cool+=1
            if self.cool>=10:
                self.level-=1
                self.cool=0
        else:
            self.cool=0
        return {"level":self.level,"temperatureTenths":round(temp*10) if temp is not None else -32768,"throttled":flags}
    def read(self):
        temp=None
        flags=0
        try: temp=int(Path("/sys/class/thermal/thermal_zone0/temp").read_text())/1000
        except (OSError,ValueError): pass
        try:
            output=subprocess.check_output(["vcgencmd","get_throttled"],timeout=1,stderr=subprocess.DEVNULL,text=True)
            flags=int(output.strip().split("=")[1],16)
        except (OSError,ValueError,IndexError,subprocess.SubprocessError): pass
        return self.sample(temp,flags)
