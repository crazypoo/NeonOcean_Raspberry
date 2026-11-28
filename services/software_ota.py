"""Owner-only software release requests. Worker checks signed release, stable launcher applies it."""
import os
import struct
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from deployment import software_release as release

class SoftwareOTA:
    def __init__(self,root,runtime,url,key):
        self.root=Path(root)
        self.runtime=Path(runtime)
        self.url=url
        self.key=key
        self.pool=ThreadPoolExecutor(max_workers=1)
        self.future=None

    def poll(self):
        if self.future is not None and self.future.done():
            future,self.future=self.future,None
            try: future.result()
            except Exception:
                release.state(self.root,phase=release.FAILED,error=1,candidate=0)

    def status(self):
        self.poll()
        d=release.read(self.root/"software-state.json")
        return struct.pack("<BBBBIII",1,d.get("phase",0),d.get("error",0),0,d.get("current",0),d.get("candidate",0),d.get("highest",0))

    def handle(self,raw,busy=False):
        self.poll()
        if len(raw)!=2 or raw[0]!=1 or busy:
            raise ValueError("invalid or busy software command")
        data=release.read(self.root/"software-state.json")
        if self.future or data.get("phase") in (release.QUEUED,release.INSTALLING,release.TRIAL):
            raise ValueError("software update busy")
        if raw[1]==1:
            release.state(self.root,phase=release.CHECKING,error=0,candidate=0)
            self.future=self.pool.submit(release.check,self.root,self.url,self.key)
        elif raw[1]==2:
            if data.get("phase")!=release.AVAILABLE or not (self.root/"candidate.zip").is_file():
                raise ValueError("verified candidate required")
            release.state(self.root,phase=release.QUEUED,error=0)
            (self.runtime/"software-restart").touch()
        else:
            raise ValueError("unknown software operation")

    def installing(self):
        return release.read(self.root/"software-state.json").get("phase")==release.QUEUED

    def close(self):
        self.pool.shutdown(wait=False,cancel_futures=True)
