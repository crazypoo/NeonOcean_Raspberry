"""Native WebRTC stats/RTCP evidence, no transport identifiers in diagnostics."""
import math
import threading
import time
import logging

class Feedback:
    def __init__(self):
        self.lock=threading.Lock()
        self.pending=False
        self.last=0.0
        self.snapshot_value={}
        self.force_requests=0
        self.congestion_streak=0
        self.previous=None

    def event(self):
        with self.lock:
            self.force_requests+=1

    def snapshot(self):
        with self.lock:
            return dict(self.snapshot_value,forceKeyUnitEvents=self.force_requests)

    def sample(self,rtc,Gst):
        now=time.monotonic()
        with self.lock:
            if self.pending or now-self.last<2:
                return
            self.pending=True
            self.last=now
        def done(promise,*_):
            result={}
            try:
                if promise.wait()==Gst.PromiseResult.REPLIED:
                    result=read_stats(promise.get_reply())
            except Exception:
                pass
            finally:
                with self.lock:
                    self.pending=False
                    self.snapshot_value=result
        try:
            rtc.emit("get-stats",None,Gst.Promise.new_with_change_func(done,None,None))
        except Exception:
            with self.lock:
                self.pending=False

    def congested(self):
        """Advisory based on remote receiver reports, never infer loss from local RTP."""
        with self.lock:
            d=self.snapshot_value
            if not d:
                self.congestion_streak=0
                self.previous=d
                return False
            if d is self.previous:
                return self.congestion_streak>=3
            self.previous=d
            loss=d.get("fractionLost")
            rtt=d.get("roundTripTimeMs")
            bad=(loss is not None and loss>=.08) or (rtt is not None and rtt>=350)
            self.congestion_streak=self.congestion_streak+1 if bad else 0
            return self.congestion_streak>=3

def read_stats(reply):
    if reply is None:
        return {}
    out={}
    counters={"packets-sent":"packetsSent","bytes-sent":"bytesSent","nack-count":"nackCount",
              "pli-count":"pliCount","fir-count":"firCount"}
    for i in range(min(reply.n_fields(),128)):
        v=reply.get_value(reply.nth_field_name(i))
        if not hasattr(v,"get_value") or not hasattr(v,"has_field"):
            continue
        kind=v.get_value("type") if v.has_field("type") else None
        kind=getattr(kind,"value_nick","")
        if kind=="outbound-rtp":
            for key,label in counters.items():
                value=v.get_value(key) if v.has_field(key) else None
                if type(value) is int and 0<=value<=2**53-1:
                    out[label]=out.get(label,0)+value
        if kind=="remote-inbound-rtp":
            for key,label,factor,limit in (("fraction-lost","fractionLost",1,1),
                                         ("round-trip-time","roundTripTimeMs",1000,60)):
                value=v.get_value(key) if v.has_field(key) else None
                if type(value) in (float,int) and math.isfinite(value) and 0<=value<=limit:
                    out[label]=max(out.get(label,0),round(value*factor,3))
    return out

def offered_feedback(sdp,pt):
    lines=set(sdp.splitlines())
    return {kind for kind in ("nack","nack pli","ccm fir") if
            f"a=rtcp-fb:{pt} {kind}" in lines or f"a=rtcp-fb:* {kind}" in lines}
