"""Bounded on-demand encoder qualification and progress watchdog. No GI imports."""
from collections import Counter
import re
import threading
import time
import logging
from .liveview_h264 import RANK

def annexb_evidence(raw):
    units=[unit for unit in re.split(rb"\x00\x00(?:\x00)?\x01",raw)[1:] if unit]
    counts=Counter(unit[0]&31 for unit in units)
    # Probe requests 24 single-slice frames, require multiple VCL and IDR units.
    sps=next((unit for unit in units if unit[0]&31==7 and len(unit)>=4),None)
    return {"nalTypes":sorted(counts),"vclUnits":counts[1]+counts[5],"idrUnits":counts[5],
            "profileLevelId":sps[1:4].hex() if sps else None,
            "encoded":bool(sps and counts[8] and counts[5]>=2 and counts[1]+counts[5]>=12
                      and sps[1]==0x42 and sps[2]&0x4f==0x40)}

class EncoderQualification:
    """One finite subprocess probe at a time, no idle encoder or blocking GLib wait."""
    def __init__(self,probe,clock=time.monotonic):
        self.probe=probe
        self.clock=clock
        self.lock=threading.Lock()
        self.active=None
        self.cache={}

    def status(self,quality):
        with self.lock:
            value=self.cache.get(quality)
            if value and value[0]>self.clock():
                return dict(value[1])
            if self.active==quality:
                return {"state":"probing","reason":None}
            return {"state":"unknown","reason":None}

    def request(self,quality):
        with self.lock:
            value=self.cache.get(quality)
            if value and value[0]>self.clock():
                return dict(value[1])
            if self.active is not None:
                return {"state":"probing" if self.active==quality else "busy","reason":None}
            self.active=quality
        def run():
            try:
                value=self.probe("v4l2",quality)
                good=value.get("hardwareEncodingVerified") is True and value.get("encoded") is True
                reason=value.get("reason")
                if reason not in ("encode_failed","encode_timeout","encode_io_error","gst_launch_missing",
                                  "h264_level_mismatch","insufficient_continuous_constrained_baseline_output"):
                    reason="hardware_probe_failed"
                result={"state":"verified" if good else "failed",
                        "reason":None if good else reason}
                for field in ("requestedLevel","minimumLevel","actualLevel"):
                    if value.get(field) in RANK:
                        result[field]=value[field]
                profile_id=value.get("profileLevelId")
                if isinstance(profile_id,str) and re.fullmatch(r"[0-9a-f]{6}",profile_id):
                    result["profileLevelId"]=profile_id
                logging.info("LIVEVIEW V4L2 qualification profile=%s result=%s",quality,result)
            except Exception:
                result={"state":"failed","reason":"hardware_probe_exception"}
            with self.lock:
                self.cache[quality]=(self.clock()+(300 if result["state"]=="verified" else 60),result)
                self.active=None
        threading.Thread(target=run,name="neon-v4l2-qualify",daemon=True).start()
        return {"state":"probing","reason":None}

    def busy(self):
        with self.lock:
            return self.active is not None

    def invalidate(self,quality):
        with self.lock:
            self.cache[quality]=(self.clock()+60,{"state":"failed","reason":"hardware_runtime_failed"})

class MediaProgress:
    """Independent producer, encoded and packet stages. The owner reads a snapshot."""
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.lock=threading.Lock()
        self.started=clock()
        self.counts={k:0 for k in ("capture","encoded","rtp")}
        self.last={k:self.started for k in self.counts}

    def advance(self,stage):
        with self.lock:
            self.counts[stage]+=1
            self.last[stage]=self.clock()

    def snapshot(self):
        with self.lock:
            now=self.clock()
            return {k+"Count":self.counts[k] for k in self.counts}|{k+"AgeMs":int(max(0,now-self.last[k])*1000) for k in self.counts}

    def fault(self,connected):
        d=self.snapshot()
        if d["captureAgeMs"]>8000:
            return "live_capture_frame_timeout"
        if d["captureCount"]>=3 and d["encodedAgeMs"]>5000:
            return "live_encoder_output_timeout"
        if connected and d["encodedCount"]>=3 and d["rtpAgeMs"]>5000:
            return "live_rtp_output_timeout"
        return None
