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
    # The 512 MiB profile keeps the protocol available but caps the requested
    # hardware stream to the low bounded frame size.  This is presentation
    # only; the ecology and world snapshot are untouched.
    if os.getenv("NEONOCEAN_RESOURCE_PROFILE")=="ultra_lite" and name=="standard":
        name="low"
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

def raw_encoder_pipeline(encoder,width,height,fps,kbps,level=None):
    limit=width*height*3
    enc,caps=encoder_caps(encoder,width,height,fps,kbps,level)
    return (f"appsrc name=frames is-live=true format=time do-timestamp=true block=false "
            f"max-buffers=1 max-bytes={limit} leaky-type=downstream "
            f"caps=video/x-raw,format=RGB,width={width},height={height},framerate={fps}/1 "
            "! queue max-size-buffers=1 max-size-bytes=0 max-size-time=0 leaky=downstream "
            "! videoconvert ! video/x-raw,format=I420 ! "
            +enc+" ! "+caps+
            " ! h264parse name=parser config-interval=-1 ")

def rtp_pipeline(pt):
    if type(pt) is not int or not 96<=pt<=127:
        raise ValueError("invalid RTP payload")
    return (f"rtph264pay name=pay pt={pt} config-interval=-1 "
            f"! application/x-rtp,media=video,encoding-name=H264,payload={pt},clock-rate=90000,packetization-mode=(string)1 ! rtc.")

def pipeline_description(encoder,width,height,fps,kbps,pt,level=None):
    # Preserve the single-peer path and raw-frame backpressure.
    return ("webrtcbin name=rtc bundle-policy=max-bundle "+
            raw_encoder_pipeline(encoder,width,height,fps,kbps,level)+"! "+rtp_pipeline(pt))

def shared_encoder_description(encoder,width,height,fps,kbps,level=None):
    return (raw_encoder_pipeline(encoder,width,height,fps,kbps,level)+
            "! video/x-h264,stream-format=byte-stream,alignment=au "
            "! appsink name=encoded emit-signals=true sync=false max-buffers=2 drop=false")

def shared_peer_description(pt):
    # Encoded data is never leaky inside the prediction chain. The feeder
    # only pushes to a free appsrc slot; fanout recovers overflow at IDR+SPS+PPS.
    return ("webrtcbin name=rtc bundle-policy=max-bundle "
            "appsrc name=frames is-live=true format=time do-timestamp=true block=false "
            "max-buffers=1 max-bytes=1048576 leaky-type=none "
            "caps=video/x-h264,stream-format=byte-stream,alignment=au "
            "! h264parse name=parser config-interval=-1 ! "+rtp_pipeline(pt))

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
