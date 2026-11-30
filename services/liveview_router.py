"""Optional bounded shared media router; default remains the legacy single peer."""
import os
import time
from .liveview import LiveTestService
from .liveview_shared import SharedEncoder
from .liveview_wire import LiveWireError

class LiveViewRouter:
    def __init__(self,authorize,clock=time.monotonic):
        self.authorize=authorize
        self.clock=clock
        self.control=LiveTestService(authorize,clock)
        self.hub=SharedEncoder(self.control.runtime,2)
        self.control.budget=self.hub.budget
        self.children={}
        self.used={}
        # Keep the unmodified SMPTE path exclusive of the aquarium group.
        self.exclusive=LiveTestService(authorize,clock,qualification=self.control.qualification)
    def active(self):
        return [c for c in self.children.values() if c.peer is not None or c.retiring is not None]
    def capabilities(self):
        cap=self.control.capabilities()
        cap.update(sharedMedia=True,maxViewers=2,activeViewers=sum(c.peer is not None for c in self.children.values()),
                   sharedEncoder=self.hub.spec[0] if self.hub.spec else None,
                   sharedProfile=("low" if self.hub.spec[1]==320 else "standard") if self.hub.spec else None,
                   sharedStarting=bool(self.hub.reserved and self.hub.pipeline is None),
                   mediaBusy=bool(self.exclusive.peer or self.exclusive.retiring or self.hub.retiring
                                  or self.control.qualification.busy() or len(self.active())>=2))
        return cap
    def tick(self):
        self.exclusive.tick()
        self.hub.tick()
        if self.hub.fault and not self.hub.fault_reported:
            self.hub.fault_reported=True
            if self.hub.spec and self.hub.spec[0]=="v4l2" and self.hub.fault.startswith("live_shared_encoder_"):
                quality="low" if self.hub.spec[1]==320 else "standard"
                self.control.qualification.invalidate(quality)
        now=self.clock()
        self.used={sid:until for sid,until in self.used.items() if until>now}
        for sid,c in list(self.children.items()):
            c.tick()
            if c.peer is None and c.retiring is None and not any(v[-1]>now for v in c.terminal.values()):
                self.children.pop(sid,None)
        return True
    def command(self,token,identity,cmd):
        self.tick()
        op=cmd["op"]
        if op=="capabilities":
            return self.capabilities()
        if op=="probe":
            if self.hub.budget.tier==2:
                return {"state":"unavailable","reason":"live_media_budget_paused"}
            if self.hub.spec is not None:
                if self.hub.spec[0]=="v4l2" and self.hub.evidence and not self.hub.fault and not self.hub.retiring:
                    quality="low" if self.hub.spec[1]==320 else "standard"
                    if cmd["profile"]==quality:
                        return dict(self.hub.evidence,state="verified")
                return {"state":"busy","reason":"shared_encoder_active"}
            if self.exclusive.peer or self.exclusive.retiring or self.active() or self.hub.retiring:
                return {"state":"busy","reason":"media_busy"}
            return self.control.command(token,identity,cmd)
        sid=cmd["sessionId"]
        if op=="offer":
            if sid in self.used or len(self.used)>=64:
                raise LiveWireError("live_peer_busy_or_replay")
            if cmd.get("source","test")=="test":
                if self.active() or self.hub.retiring or self.control.qualification.busy():
                    raise LiveWireError("live_shared_busy")
                self.used[sid]=self.clock()+600
                return self.exclusive.command(token,identity,cmd)
            if self.exclusive.peer or self.exclusive.retiring or self.hub.retiring or self.control.qualification.busy() or len(self.active())>=2:
                raise LiveWireError("live_shared_busy")
            if self.hub.spec is not None:
                encoder,w,*_=self.hub.spec
                # Both clients must explicitly request the same configuration,
                # or Auto may join the existing encoder without spawning another.
                if cmd.get("encoder","auto") not in ("auto",encoder):
                    raise LiveWireError("live_shared_profile_mismatch")
                if encoder=="v4l2" and cmd.get("profile","low")!=("low" if w==320 else "standard"):
                    raise LiveWireError("live_shared_profile_mismatch")
                if self.hub.pipeline is None or self.hub.evidence is None:
                    raise LiveWireError("live_shared_starting")
                cmd=dict(cmd,encoder=encoder)
            self.used[sid]=self.clock()+600
            child=LiveTestService(self.authorize,self.clock,self.hub,self.control.qualification)
            self.children[sid]=child
            try:
                return child.command(token,identity,cmd)
            except Exception:
                child.close("start_failed")
                raise
        child=self.children.get(sid)
        if child is not None:
            return child.command(token,identity,cmd)
        return self.exclusive.command(token,identity,cmd)
    def close(self,reason="stopped"):
        for child in self.children.values():
            child.close(reason)
        self.exclusive.close(reason)

def create_live_service(authorize):
    if os.getenv("NEONOCEAN_LIVE_SHARED")=="1":
        return LiveViewRouter(authorize)
    return LiveTestService(authorize)


def request_media_reset(service):
    """Close only media, retain authorization, replay and terminal ledgers.
    Called from the owner, never restart Godot or BlueZ."""
    service.close("live_media_reset")

def media_idle(service):
    if isinstance(service,LiveViewRouter):
        return not (service.active() or service.exclusive.peer or service.exclusive.retiring
                    or service.hub.retiring or service.hub.pipeline or service.control.qualification.busy())
    return not (service.peer or service.retiring or service.qualification.busy())
