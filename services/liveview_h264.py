"""Conservative H.264 Constrained Baseline level policy (ITU-T H.264 Annex A).
RFC 6184 profile-level-id parsing; only the existing 0x42 constrained-baseline
family is accepted. Do not use receiver extensions to raise its advertised limit.
"""
from dataclasses import dataclass
import re

# (level name, level_idc, MaxFS macroblocks, MaxMBPS, MaxBR kbit/s)
# Order is normative: level 1b is between 1 and 1.1.
LIMITS=(
    ("1",10,99,1485,64), ("1b",11,99,1485,128),
    ("1.1",11,396,3000,192), ("1.2",12,396,6000,384),
    ("1.3",13,396,11880,768), ("2",20,396,11880,2000),
    ("2.1",21,792,19800,4000), ("2.2",22,1620,20250,4000),
    ("3",30,1620,40500,10000), ("3.1",31,3600,108000,14000),
    ("3.2",32,5120,216000,20000), ("4",40,8192,245760,20000),
    ("4.1",41,8192,245760,50000), ("4.2",42,8704,522240,50000),
    ("5",50,22080,589824,135000), ("5.1",51,36864,983040,240000),
    ("5.2",52,36864,2073600,240000),
)
RANK={row[0]:i for i,row in enumerate(LIMITS)}
IDC={row[0]:row[1] for row in LIMITS}
PREFERRED_LEVEL="3.1"

def minimum_level(width,height,fps,kbps):
    if any(type(v) is not int or v<=0 for v in (width,height,fps,kbps)):
        raise ValueError("invalid H264 dimensions or rate")
    w,h=(width+15)//16,(height+15)//16
    fs=w*h
    for name,_,max_fs,max_mbps,max_br in LIMITS:
        if fs<=max_fs and fs*fps<=max_mbps and kbps<=max_br and max(w,h)**2<=8*max_fs:
            return name
    raise ValueError("H264 limits exceeded")

def parse_profile_level(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9a-fA-F]{6}",value):
        raise ValueError("invalid profile-level-id")
    profile,flags,idc=bytes.fromhex(value)
    if profile!=0x42 or flags&0x4f!=0x40:
        raise ValueError("constrained baseline required")
    if idc==11 and flags&0x10:
        return "1b"
    for name,code,*_ in LIMITS:
        if code==idc and name!="1b":
            return name
    raise ValueError("unsupported H264 level")

def profile_level_id(level):
    if level not in RANK:
        raise ValueError("invalid H264 level")
    return "42"+("f0" if level=="1b" else "e0")+f"{IDC[level]:02x}"

def default_level(width,height,fps,kbps):
    floor=minimum_level(width,height,fps,kbps)
    return max((floor,PREFERRED_LEVEL),key=RANK.get)

@dataclass(frozen=True)
class Codec:
    payload: int
    profile_level: str
    level: str

def choose_codec(codecs,width,height,fps,kbps,encoder):
    """Hardware only at exactly the locally qualified configuration. Software
    may choose a lower level within the receiver's advertised limit.
    """
    floor=minimum_level(width,height,fps,kbps)
    preferred=default_level(width,height,fps,kbps)
    if encoder not in ("v4l2","software"):
        raise ValueError("unsupported encoder")
    candidates=[c for c in codecs if RANK[c.level]>=RANK[floor]]
    if encoder=="v4l2":
        for c in candidates:
            if RANK[c.level]>=RANK[preferred]:
                return c,preferred
    else:
        for c in candidates:
            if RANK[c.level]>=RANK[preferred]:
                return c,preferred
        if candidates:
            c=max(candidates,key=lambda c:RANK[c.level])
            return c,c.level
    raise ValueError("no compatible H264 level")

def valid_actual_level(actual,minimum,maximum):
    return actual in RANK and RANK[minimum]<=RANK[actual]<=RANK[maximum]

def checked_probe_id(evidence,minimum,maximum):
    """Only advertise measured SPS from a successful matching encode probe."""
    if evidence.get("encoded") is not True:
        raise ValueError("encoder preflight failed")
    value=evidence.get("profileLevelId")
    actual=parse_profile_level(value)
    if not valid_actual_level(actual,minimum,maximum):
        raise ValueError("preflight SPS outside selected level")
    return value.lower(),actual
