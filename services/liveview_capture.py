"""Private runtime latest-frame bridge, no network or Godot objects."""
import json
import os
import stat
import struct
import time
import tempfile
from pathlib import Path
from .liveview_h264 import default_level,minimum_level,RANK

HEADER=struct.Struct("<4s36sIIII")
PROFILES={"low":(320,180,5,300), "standard":(640,360,10,700)}
MAX_FRAME=HEADER.size+640*360*3

def profile(name,encoder):
    if name not in PROFILES or encoder not in ("software","v4l2"):
        raise ValueError("invalid capture profile")
    # Never silently upscale software load on a Pi.
    return PROFILES["low" if encoder=="software" else name]

def encoder_description(encoder,fps,kbps):
    if encoder=="software":
        return f"x264enc name=videoencoder tune=zerolatency speed-preset=ultrafast bitrate={kbps} key-int-max={fps} bframes=0"
    if encoder=="v4l2":
        return ('v4l2h264enc name=videoencoder extra-controls="controls,'
                f'video_bitrate={kbps*1000},h264_i_frame_period={fps},repeat_sequence_header=1;"')
    raise ValueError("invalid encoder")

def encoder_caps(encoder,width,height,fps,kbps,level=None):
    """One exact encoder + level configuration for both probe and live media."""
    level=level or default_level(width,height,fps,kbps)
    if level not in RANK or RANK[level]<RANK[minimum_level(width,height,fps,kbps)]:
        raise ValueError("H264 level insufficient")
    if encoder=="v4l2" and level!=default_level(width,height,fps,kbps):
        raise ValueError("unqualified hardware level")
    # Level 3.1 is a V4L2 driver startup requirement, not an x264
    # requirement. Let x264 select a valid level from downstream caps
    # as in the working pre-PERF-016 software path. The parser checks the
    # actual level against the negotiated ceiling before sending.
    caps="video/x-h264,profile=(string)constrained-baseline"
    if encoder=="v4l2":
        caps+=f",level=(string){level}"
    return encoder_description(encoder,fps,kbps),caps

def pipeline_description(encoder,width,height,fps,kbps,pt,level=None):
    # GStreamer >=1.20: latest raw frame wins, never discard encoded delta frames.
    limit=width*height*3
    enc,caps=encoder_caps(encoder,width,height,fps,kbps,level)
    return ("webrtcbin name=rtc bundle-policy=max-bundle "
            f"appsrc name=frames is-live=true format=time do-timestamp=true block=false "
            f"max-buffers=1 max-bytes={limit} leaky-type=downstream "
            f"caps=video/x-raw,format=RGB,width={width},height={height},framerate={fps}/1 "
            "! queue max-size-buffers=1 max-size-bytes=0 max-size-time=0 leaky=downstream "
            "! videoconvert ! video/x-raw,format=I420 ! "
            +enc+" ! "+caps+
            " ! h264parse name=parser config-interval=-1 "
            f"! rtph264pay name=pay pt={pt} config-interval=-1 "
            f"! application/x-rtp,media=video,encoding-name=H264,payload={pt},clock-rate=90000,packetization-mode=(string)1 ! rtc.")

class LatestFrame:
    def __init__(self,runtime,sid,width,height,fps):
        self.root=Path(runtime)
        self.sid=sid
        self.width=width
        self.height=height
        self.fps=fps
        self.sequence=0
        self.pushed=0
        self.dropped=0
        self.last_frame=time.monotonic()
        self.last_renew=0.0
        self.last_signature=None
        self.readback_us=0
        self.frame_age_ms=0
        self.renew()

    def renew(self):
        now=time.monotonic()
        if now-self.last_renew < .5:
            return
        # Ephemeral lease: atomic rename without persistence fsync on the GLib owner.
        fd,tmp=tempfile.mkstemp(prefix=".liveview-lease-",dir=self.root)
        try:
            with os.fdopen(fd,"w") as file:
                json.dump({"id":self.sid,"width":self.width,"height":self.height,
                           "fps":self.fps,"expires":time.time()+2.0},file,separators=(",",":"))
            os.replace(tmp,self.root/"liveview-capture.json")
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        self.last_renew=now

    def close(self):
        for name in ("liveview-capture.json","liveview-frame.rgb"):
            (self.root/name).unlink(missing_ok=True)

    def read(self,renew=True):
        """Read only a fresh complete frame; feeder never owns the capture lease."""
        if renew:
            self.renew()
        try:
            fd=os.open(self.root/"liveview-frame.rgb",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        with os.fdopen(fd,"rb") as file:
            info=os.fstat(file.fileno())
            signature=(info.st_ino,info.st_mtime_ns,info.st_size)
            if signature==self.last_signature:
                return None
            self.last_signature=signature
            size=HEADER.size+self.width*self.height*3
            if not stat.S_ISREG(info.st_mode) or info.st_size!=size or size>MAX_FRAME:
                return None
            age=time.time()-info.st_mtime
            if age < -0.1 or age > .75:
                return None
            raw=file.read(size+1)
        if len(raw)!=size:
            return None
        magic,identity,seq,w,h,readback=HEADER.unpack_from(raw)
        if magic!=b"NLV1" or identity!=self.sid.encode("ascii") or (w,h)!=(self.width,self.height) or seq<=self.sequence:
            return None
        self.dropped+=max(0,seq-self.sequence-1)
        self.sequence=seq
        self.readback_us=readback
        self.frame_age_ms=round(max(0,age)*1000,2)
        self.last_frame=time.monotonic()
        return raw[HEADER.size:]
