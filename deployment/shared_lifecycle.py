"""Optional observation worker lifecycle. Never grants ecological authority."""
import os
import signal
import subprocess
import time
from pathlib import Path

class SharedLifecycle:
    def __init__(self,env,repo,runtime,base,clock=time.monotonic):
        self.env=dict(env);self.repo=Path(repo);self.runtime=Path(runtime);self.base=Path(base)
        self.clock=clock;self.child=None;self.next_start=0;self.opening_control=None
        self.enabled=env.get("NEONOCEAN_SHARED_OBSERVATION")=="1" and bool(env.get("NEONOCEAN_WORLD_MASTER")) and bool(env.get("NEONOCEAN_SHARED_POLICY"))
    def remove_status(self):
        try: (self.runtime/"shared-observation-v1.json").unlink(missing_ok=True)
        except OSError: pass
    def tick(self,allowed=True):
        if not self.enabled: return
        from services import shared_control
        if not shared_control.managed_runtime_allowed(self.env):
            self.stop();return
        try: control=shared_control.read(self.env["NEONOCEAN_WORLD_MASTER"])
        except (OSError,ValueError,TypeError,RecursionError):
            self.stop();return
        if not allowed or control["paused"]:
            self.stop();return
        if self.child is not None:
            if self.child.poll() is None and self.opening_control==control: return
            self.stop()
            if self.child is not None: return
        now=self.clock()
        if now<self.next_start: return
        self.next_start=now+30
        root=self.env.get("NEONOCEAN_SHARED_ROOT",str(self.base/"shared-identity"))
        cmd=[self.env.get("NEONOCEAN_PYTHON","python3"),"-m","services.shared_auto","--root",root,
             "--policy",self.env["NEONOCEAN_SHARED_POLICY"],"--master",self.env["NEONOCEAN_WORLD_MASTER"],
             "--repo",str(self.repo),"--runtime",str(self.runtime)]
        if self.env.get("NEONOCEAN_SHARED_LAYOUT"):
            cmd.extend(("--layout",self.env["NEONOCEAN_SHARED_LAYOUT"]))
        # Do not inherit BLE/OTA secrets or engine mutation flags.
        allowed_env={"PATH","HOME","USER","LOGNAME","LANG","LC_ALL","XDG_RUNTIME_DIR","DBUS_SESSION_BUS_ADDRESS","TZ",
                     "NEONOCEAN_MANAGED_RELEASE","NEONOCEAN_RELEASE_ROOT","NEONOCEAN_SHARED_STABLE_RUNTIME"}
        child_env={k:v for k,v in self.env.items() if k in allowed_env or k.startswith("LC_")}
        from services.shared_control import managed_runtime_allowed
        if self.env.get("NEONOCEAN_SHARED_V2_OBSERVATION")=="1" and managed_runtime_allowed(self.env):
            child_env["NEONOCEAN_SHARED_V2_OBSERVATION"]="1"
        if self.env.get("NEONOCEAN_SHARED_SETTLED_OBSERVATION")=="1" and managed_runtime_allowed(self.env):
            child_env["NEONOCEAN_SHARED_SETTLED_OBSERVATION"]="1"
        # Scope receipt/contact mailbox producers to the exact active frame.
        # They cannot execute the frame; independent contact additionally
        # needs managed mesh and membership epoch, with commit-time gates.
        if (self.env.get("NEONOCEAN_SHARED_V2_FRAME")=="1"
                and self.env.get("NEONOCEAN_SHARED_RESOURCE_FRAME")=="1"
                and self.env.get("NEONOCEAN_SHARED_V2_FRAME_CONFIG")
                and managed_runtime_allowed(self.env)):
            child_env["NEONOCEAN_SHARED_RECEIPT_FRAME_CONFIG"]=self.env["NEONOCEAN_SHARED_V2_FRAME_CONFIG"]
            if self.env.get("NEONOCEAN_SHARED_V2_DELIVERY_CONFIG"):
                child_env["NEONOCEAN_SHARED_OBSERVATION_DELIVERY_CONFIG"]=self.env["NEONOCEAN_SHARED_V2_DELIVERY_CONFIG"]
                if self.env.get("NEONOCEAN_SHARED_MEMBERSHIP_EPOCH"):
                    child_env["NEONOCEAN_SHARED_MEMBERSHIP_EPOCH"]=self.env["NEONOCEAN_SHARED_MEMBERSHIP_EPOCH"]
        # A new worker must not inherit the previous worker's published lease.
        self.remove_status()
        self.opening_control=control
        try: self.child=subprocess.Popen(cmd,cwd=self.repo,env=child_env,start_new_session=True,stdout=subprocess.DEVNULL)
        except OSError: self.remove_status()
    def stop(self):
        if not self.enabled: return
        child=self.child;self.child=None
        if child is not None:
            # New process group includes Avahi publisher; terminate even if
            # the parent exited unexpectedly. No unrelated service is stopped.
            try: os.killpg(child.pid,signal.SIGTERM)
            except ProcessLookupError: pass
            try: child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try: os.killpg(child.pid,signal.SIGKILL)
                except ProcessLookupError: pass
                try: child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    # Keep the process handle; no new child until it exits.
                    self.child=child
        self.remove_status()
