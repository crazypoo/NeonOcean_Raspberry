"""Opt-in one-encoder group with bounded AU copies and independent peer clocks.

GLib owner controls leases and lifecycle. Streaming/feeder callbacks never
touch signaling, pairing, or another viewer's pipeline.
"""
import logging
import threading
import time
import uuid
from .liveview_capture import LatestFrame, shared_encoder_description
from .liveview_fanout import Fanout, MAX_AU
from .liveview_health import MediaProgress, annexb_evidence
from .liveview_h264 import parse_profile_level,valid_actual_level,minimum_level
from .liveview_wire import LiveWireError
from .liveview_diagnostics import media_error_details,media_caps_snapshot
from .liveview_budget import MediaBudget,reduced_fps

class SharedEncoder:
    def __init__(self,runtime,limit=2):
        self.runtime=runtime
        self.limit=limit
        self.budget=MediaBudget(runtime)
        self.fanout=Fanout(limit)
        self.spec=None
        self.reserved=set()
        self.evidence=None
        self.pipeline=None
        self.capture=None
        self.retiring=False
        self.fault=None
        self.fault_reported=False
        self.worker=None
        self.stop=None
        self.Gst=self.GLib=None
        self.progress=MediaProgress()
        self.last_keyframe=0.0
        self.keyframe_requests=0
        self.keyframe_sent=0
        self.last_caps=None

    def reserve(self,sid,spec):
        if self.retiring or self.fault or len(self.reserved)>=self.limit or sid in self.reserved:
            raise LiveWireError("live_shared_busy")
        if self.spec is not None and self.spec!=spec:
            raise LiveWireError("live_shared_profile_mismatch")
        if self.reserved and (self.pipeline is None or self.evidence is None):
            raise LiveWireError("live_shared_starting")
        self.spec=spec
        self.reserved.add(sid)
        return dict(self.evidence) if self.evidence is not None else None

    def set_evidence(self,sid,evidence):
        if sid not in self.reserved:
            raise LiveWireError("live_shared_reservation_lost")
        if self.evidence is None:
            self.evidence=dict(evidence)
        elif self.evidence.get("profileLevelId")!=evidence.get("profileLevelId"):
            raise LiveWireError("live_shared_sps_mismatch")

    def attach(self,sid,Gst,GLib):
        if sid not in self.reserved or self.retiring or self.fault:
            raise LiveWireError("live_shared_busy")
        sub=self.fanout.subscribe(sid)
        if self.pipeline is not None:
            return sub
        try:
            self._start(Gst,GLib)
        except Exception:
            self.fanout.unsubscribe(sid)
            self.fault="live_shared_encoder_start_failed"
            self._stop()
            raise LiveWireError(self.fault) from None
        return sub

    def _start(self,Gst,GLib):
        self.Gst,self.GLib=Gst,GLib
        encoder,w,h,fps,kbps,level=self.spec
        floor=minimum_level(w,h,fps,kbps)
        expected=parse_profile_level(self.evidence["profileLevelId"])
        pipe=Gst.parse_launch(shared_encoder_description(encoder,w,h,fps,kbps,level))
        self.pipeline=pipe
        self.progress=MediaProgress()
        self.fault_reported=False
        self.last_caps=None
        self.capture=LatestFrame(self.runtime,str(uuid.uuid4()),w,h,fps)
        self.stop=threading.Event()
        stop=self.stop
        capture=self.capture
        progress=self.progress
        frames=pipe.get_by_name("frames")
        sink=pipe.get_by_name("encoded")
        def sample_ready(sink):
            try:
                sample=sink.emit("pull-sample")
                if sample is None or stop.is_set():
                    return Gst.FlowReturn.FLUSHING
                buf=sample.get_buffer()
                caps=sample.get_caps()
                st=caps.get_structure(0)
                actual=st.get_string("level")
                if st.get_string("profile")!="constrained-baseline" or not valid_actual_level(actual,floor,level) or actual!=expected:
                    self.fault="live_shared_encoder_caps_mismatch"
                    return Gst.FlowReturn.ERROR
                self.last_caps=actual
                if not 0<buf.get_size()<=MAX_AU:
                    self.fanout.publish(b"",0,0)
                    return Gst.FlowReturn.OK
                data=bytes(buf.extract_dup(0,buf.get_size()))
                # Validate any in-band SPS against the actual negotiated profile and level.
                evidence=annexb_evidence(data)
                if evidence.get("profileLevelId") and evidence["profileLevelId"]!=self.evidence["profileLevelId"]:
                    self.fault="live_shared_encoder_sps_mismatch"
                    return Gst.FlowReturn.ERROR
                duration=buf.duration if 0<buf.duration<=Gst.SECOND else Gst.SECOND//fps
                progress.advance("encoded")
                self.fanout.publish(data,time.monotonic_ns(),duration)
                return Gst.FlowReturn.OK
            except Exception:
                if not stop.is_set():
                    self.fault="live_shared_encoder_sample_failed"
                return Gst.FlowReturn.ERROR
        sink.connect("new-sample",sample_ready)
        if pipe.set_state(Gst.State.PLAYING)==Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("shared encoder failed")
        def feed():
            while not stop.wait(.025):
                try:
                    raw=capture.read(renew=False)
                    if raw is None or stop.is_set():
                        continue
                    progress.advance("capture")
                    if frames.get_property("current-level-buffers")>=1:
                        capture.dropped+=1
                        continue
                    buf=Gst.Buffer.new_allocate(None,len(raw),None)
                    buf.fill(0,raw)
                    buf.duration=Gst.SECOND//capture.fps
                    if frames.emit("push-buffer",buf)!=Gst.FlowReturn.OK:
                        if not stop.is_set():
                            self.fault="live_shared_encoder_push_failed"
                        break
                    capture.pushed+=1
                except Exception:
                    if not stop.is_set():
                        self.fault="live_shared_capture_worker_failed"
                    break
        self.worker=threading.Thread(target=feed,name="neon-shared-encoder",daemon=True)
        self.worker.start()
        logging.info("LIVEVIEW shared encoder started encoder=%s %dx%d/%dfps",encoder,w,h,fps)

    def tick(self):
        self.budget.sample(bool(self.reserved))
        if self.pipeline is None or self.retiring or self.fault:
            return
        try:
            if self.budget.tier==2:
                self.fault="live_media_budget_paused"
                return
            if self.budget.tier==1:
                self.capture.fps=reduced_fps(self.capture.width,self.capture.fps)
            self.capture.renew()
            msg=self.pipeline.get_bus().pop_filtered(self.Gst.MessageType.ERROR|self.Gst.MessageType.EOS)
            if msg:
                if msg.type==self.Gst.MessageType.ERROR:
                    err,debug=msg.parse_error()
                    reason,element=media_error_details(msg,err,debug)
                    logging.error("LIVEVIEW shared encoder error element=%s reason=%s",element,reason)
                    logging.info("LIVEVIEW shared encoder caps %s",media_caps_snapshot(self.pipeline))
                self.fault="live_shared_encoder_bus_error"
                return
            fault=self.progress.fault(False)
            if fault:
                self.fault=fault
                return
            now=time.monotonic()
            if now-self.last_keyframe>=1 and any(sub.consume_request() for sub in self.fanout.subscriptions()):
                self.last_keyframe=now
                self.keyframe_requests+=1
                try:
                    import gi
                    gi.require_version("GstVideo","1.0")
                    from gi.repository import GstVideo
                    event=GstVideo.video_event_new_upstream_force_key_unit(self.Gst.CLOCK_TIME_NONE,True,self.keyframe_requests)
                    if self.pipeline.get_by_name("parser").get_static_pad("src").send_event(event):
                        self.keyframe_sent+=1
                except Exception:
                    # Periodic GOP/IDR remains the recovery path; no false ACK.
                    logging.warning("LIVEVIEW shared keyframe request unavailable")
        except Exception:
            self.fault="live_shared_encoder_tick_failed"

    def detach(self,sid):
        self.fanout.unsubscribe(sid)
        if not self.fanout.subscriptions():
            self._stop()

    def release(self,sid):
        self.reserved.discard(sid)
        if not self.reserved:
            self._stop()
            if not self.retiring:
                self.spec=self.evidence=self.fault=None

    def _stop(self):
        pipe=self.pipeline
        if pipe is None or self.retiring:
            return
        self.retiring=True
        self.pipeline=None
        if self.stop is not None:
            self.stop.set()
        if self.capture is not None:
            try: self.capture.close()
            except OSError: pass
        worker=self.worker
        def retire():
            try:
                if pipe.set_state(self.Gst.State.NULL)==self.Gst.StateChangeReturn.FAILURE:
                    return
                if worker is not None:
                    worker.join()
            except Exception:
                return
            def done():
                self.retiring=False
                self.capture=self.worker=self.stop=None
                if not self.reserved:
                    self.spec=self.evidence=self.fault=None
                logging.info("LIVEVIEW shared encoder released")
                return False
            self.GLib.idle_add(done)
        threading.Thread(target=retire,name="neon-shared-retire",daemon=True).start()

class SharedPeerCapture:
    """Read-only diagnostics facade; never owns or renews the shared capture lease."""
    def __init__(self,hub,sid,sub):
        self.hub,self.sid,self.sub=hub,sid,sub
        _,self.width,self.height,self.configured_fps,_,_=hub.spec
        self.pushed=0
    @property
    def fps(self): return self.hub.capture.fps if self.hub.capture else self.configured_fps
    def renew(self): pass
    def close(self): self.hub.detach(self.sid)
    @property
    def dropped(self): return self.sub.snapshot()["dropped"]
    @property
    def sequence(self): return self.sub.snapshot()["delivered"]
    @property
    def readback_us(self):
        return self.hub.capture.readback_us if self.hub.capture else 0
    @property
    def frame_age_ms(self):
        return self.hub.capture.frame_age_ms if self.hub.capture else 0
