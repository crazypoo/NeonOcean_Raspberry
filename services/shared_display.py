"""Local calibrated observation layout, not a distributed camera or migration."""
import hashlib
import json
import math
import os
import re
import stat
import tempfile
import fcntl
from pathlib import Path

MAX_SCREENS=5
MAX_BYTES=8192
PEER=re.compile(r"[0-9a-f]{64}\Z")

def integer(v,lo,hi):
    return type(v) is int and lo<=v<=hi

def vector(v,n,lo,hi):
    return isinstance(v,list) and len(v)==n and all(integer(x,lo,hi) for x in v)

def overlap(a,b,c,d):
    return max(a,c)<min(b,d)

def layout(value):
    if not isinstance(value,dict) or set(value)!={"version","screens"} or type(value["version"]) is not int or value["version"]!=1:
        raise ValueError("display layout schema")
    rows=value["screens"]
    if not isinstance(rows,list) or not 1<=len(rows)<=MAX_SCREENS:
        raise ValueError("display screen count")
    screens=[];seen=set()
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"peer","originMm","activeMm","bezelMm","pixels"}:
            raise ValueError("display screen fields")
        peer=row["peer"]
        if not isinstance(peer,str) or not PEER.fullmatch(peer) or peer in seen:
            raise ValueError("display screen identity")
        seen.add(peer)
        if not vector(row["originMm"],2,-10000,10000) or not vector(row["activeMm"],2,20,2000) or not vector(row["bezelMm"],4,0,100) or not vector(row["pixels"],2,160,8192):
            raise ValueError("display geometry")
        x,y=row["originMm"];w,h=row["activeMm"];l,t,r,b=row["bezelMm"]
        px,py=row["pixels"]
        if abs((px/py)/(w/h)-1)>0.05:
            raise ValueError("display pixel aspect mismatch")
        screens.append({"peer":peer,"outer":[x,y,l+w+r,t+h+b],"active":[x+l,y+t,w,h],"pixels":[px,py]})
    screens.sort(key=lambda row:row["peer"])
    edges=[]
    for i,a in enumerate(screens):
        x,y,w,h=a["outer"]
        for b in screens[i+1:]:
            u,v,m,n=b["outer"]
            if overlap(x,x+w,u,u+m) and overlap(y,y+h,v,v+n):
                raise ValueError("display overlapping chassis")
            if (x+w==u or u+m==x) and overlap(y,y+h,v,v+n):
                edges.append([a["peer"],b["peer"],"horizontal"])
            elif (y+h==v or v+n==y) and overlap(x,x+w,u,u+m):
                edges.append([a["peer"],b["peer"],"vertical"])
    reached={screens[0]["peer"]}
    for _ in screens:
        for a,b,_ in edges:
            if a in reached or b in reached: reached.update((a,b))
    if reached!=seen: raise ValueError("display disconnected layout")
    left=min(s["outer"][0] for s in screens);top=min(s["outer"][1] for s in screens)
    right=max(s["outer"][0]+s["outer"][2] for s in screens)
    bottom=max(s["outer"][1]+s["outer"][3] for s in screens)
    width,height=right-left,bottom-top
    # Millimetres -> uniform shared camera scale, without stretching an
    # individual screen. Preview uses the actual bezel gaps.
    if max(width,height)>10000: raise ValueError("display extent")
    norm=max(width,height)
    for s in screens:
        x,y,w,h=s["active"]
        s["rect"]=[(x-left)/norm,(y-top)/norm,w/norm,h/norm]
        s["worldUnitsPerPixel"]=[1280/norm*w/s["pixels"][0],1280/norm*h/s["pixels"][1]]
    revision=hashlib.sha256(json.dumps(screens,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    return {"revision":revision,"extent":[width/norm,height/norm],"screens":screens,"edges":edges}

def point(screen,x,y):
    if type(x) not in (int,float) or type(y) not in (int,float) or not math.isfinite(x) or not math.isfinite(y) or not 0<=x<=1280 or not 0<=y<=720:
        raise ValueError("display local point")
    a,b,w,h=screen["rect"]
    return [a+w*x/1280,b+h*y/720]

def preview(value,topology,local_peer):
    model=layout(value)
    regions=topology["regions"]
    peers={r["peer"] for r in regions}
    if local_peer not in peers or peers!={s["peer"] for s in model["screens"]} or len(peers)!=len(regions) or any(r.get("compatible") is not True for r in regions):
        return None
    if len(peers)<2: return None
    return {"revision":model["revision"],"extent":model["extent"],"localPeer":local_peer,
            "screens":[{"peer":s["peer"],"rect":s["rect"]} for s in model["screens"]],"ecologyWrites":False}

def tile_agreement(preview_value,status,local_roster,local_revision):
    """Require the complete calibrated group to assert the same revision.

    Read-only presentation admission; no new ownership or write authority.
    """
    redacted_preview(preview_value)
    if not isinstance(local_roster,str) or not PEER.fullmatch(local_roster) or local_revision!=preview_value["revision"]:
        return False
    peers={row["peer"] for row in preview_value["screens"]}-{preview_value["localPeer"]}
    endpoints=status.get("authenticatedEndpoints",{})
    rosters=status.get("authenticatedRosters",{})
    tiles=status.get("authenticatedTileRevisions",{})
    return (status.get("members")==len(peers) and set(endpoints)==peers and set(rosters)==peers and set(tiles)==peers
            and all(rosters[p]==local_roster and tiles[p]==local_revision for p in peers))


def seams(value,preview_value):
    """Exact calibrated active-screen facing spans for local rendering.

    Geometry is derived from touching physical chassis, not a guessed
    distance threshold. The normalized shared camera keeps bezel gaps;
    vertical/offset screens are retained without authorizing migration.
    """
    model=layout(value)
    if preview_value["revision"]!=model["revision"] or preview_value["screens"]!=[
            {"peer":r["peer"],"rect":r["rect"]} for r in model["screens"]]:
        raise ValueError("display seam revision")
    screens={r["peer"]:r for r in model["screens"]}
    result=[]
    for a,b,axis in model["edges"]:
        first,second=screens[a],screens[b]
        dim=0 if axis=="horizontal" else 1
        cross=1-dim
        if first["outer"][dim]>second["outer"][dim]: first,second=second,first
        p,q=first["rect"],second["rect"]
        low=max(p[cross],q[cross])
        high=min(p[cross+2]+p[cross],q[cross+2]+q[cross])
        # A chassis may touch while its active displays do not overlap.
        if high-low<=1e-9: continue
        result.append({"first":first["peer"],"second":second["peer"],"axis":axis,
                       "span":[low,high]})
    return {"version":1,"revision":model["revision"],"edges":result}


def redacted_seams(value,preview_value):
    """Redact private peer IDs to indices in the exact preview screen order."""
    redacted_preview(preview_value)
    if (not isinstance(value,dict) or set(value)!={"version","revision","edges"}
            or type(value["version"]) is not int or value["version"]!=1
            or value["revision"]!=preview_value["revision"]
            or not isinstance(value["edges"],list) or len(value["edges"])>10):
        raise ValueError("display seams")
    indices={r["peer"]:i for i,r in enumerate(preview_value["screens"])}
    seen=set();result=[]
    for row in value["edges"]:
        if (not isinstance(row,dict) or set(row)!={"first","second","axis","span"}
                or row["first"] not in indices or row["second"] not in indices
                or row["first"]==row["second"] or row["axis"] not in ("horizontal","vertical")):
            raise ValueError("display seam identity")
        a,b=indices[row["first"]],indices[row["second"]]
        key=tuple(sorted((a,b)))
        if key in seen: raise ValueError("display seam duplicate")
        seen.add(key)
        p,q=(preview_value["screens"][i]["rect"] for i in (a,b))
        dim=0 if row["axis"]=="horizontal" else 1
        cross=1-dim
        span=row["span"]
        low=max(p[cross],q[cross]);high=min(p[cross]+p[cross+2],q[cross]+q[cross+2])
        if (not isinstance(span,list) or len(span)!=2
                or not all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=1 for v in span)
                or high<=low or q[dim]-(p[dim]+p[dim+2])< -1e-6
                or abs(span[0]-low)>1e-6 or abs(span[1]-high)>1e-6):
            raise ValueError("display seam geometry")
        result.append({"first":a,"second":b,"axis":row["axis"],"span":list(span)})
    return result


def read_config(path):
    fd=os.open(Path(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size>MAX_BYTES:
            raise ValueError("display config permissions")
        raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise ValueError("display config size")
    def pairs(items):
        result={}
        for k,v in items:
            if k in result: raise ValueError("display duplicate key")
            result[k]=v
        return result
    value=json.loads(raw,object_pairs_hook=pairs)
    layout(value)
    return value


def save_config(path,value,expected_revision):
    """Owner-only compare-and-replace; no network writes or policy changes."""
    path=Path(path)
    parent=path.parent
    st=parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
        raise ValueError("display config directory must be private")
    model=layout(value)
    raw=json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    if len(raw)>MAX_BYTES: raise ValueError("display config size")
    fd=os.open(parent/".shared-layout.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError("display config lock")
        fcntl.flock(fd,fcntl.LOCK_EX)
        current=layout(read_config(path))["revision"] if path.exists() or path.is_symlink() else None
        if current!=expected_revision: raise ValueError("display config changed; reload")
        tmpfd,tmp=tempfile.mkstemp(prefix=".layout-",dir=parent)
        try:
            with os.fdopen(tmpfd,"wb") as f:
                f.write(raw);f.flush();os.fsync(f.fileno())
            os.replace(tmp,path)
            dirfd=os.open(parent,os.O_RDONLY|os.O_DIRECTORY)
            try: os.fsync(dirfd)
            finally: os.close(dirfd)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
        return model
    finally: os.close(fd)

def redacted_preview(value):
    """Bounded presentation-only mobile geometry, no peer fingerprints."""
    if not isinstance(value,dict) or set(value)!={"revision","extent","localPeer","screens","ecologyWrites"} or value["ecologyWrites"] is not False or not isinstance(value["revision"],str) or not PEER.fullmatch(value["revision"]) or not isinstance(value["localPeer"],str) or not PEER.fullmatch(value["localPeer"]):
        raise ValueError("display preview")
    extent=value["extent"];screens=value["screens"]
    def unit(v): return type(v) in (int,float) and math.isfinite(v) and 0<=v<=1
    if not isinstance(extent,list) or len(extent)!=2 or not all(unit(v) and v>0 for v in extent) or not isinstance(screens,list) or not 2<=len(screens)<=MAX_SCREENS:
        raise ValueError("display preview geometry")
    result=[];seen=set()
    for row in screens:
        if not isinstance(row,dict) or set(row)!={"peer","rect"} or not isinstance(row["peer"],str) or not PEER.fullmatch(row["peer"]) or row["peer"] in seen:
            raise ValueError("display preview screen")
        seen.add(row["peer"])
        rect=row["rect"]
        if not isinstance(rect,list) or len(rect)!=4 or not all(unit(v) for v in rect):
            raise ValueError("display preview rect")
        x,y,w,h=rect
        if w<=0 or h<=0 or x+w>extent[0]+1e-6 or y+h>extent[1]+1e-6:
            raise ValueError("display preview bounds")
        for prior in result:
            a,b,c,d=prior["rect"]
            if min(x+w,a+c)-max(x,a)>1e-6 and min(y+h,b+d)-max(y,b)>1e-6:
                raise ValueError("display preview overlap")
        result.append({"local":row["peer"]==value["localPeer"],"rect":list(rect)})
    if value["localPeer"] not in seen: raise ValueError("display preview local screen")
    return {"extent":list(extent),"screens":result}
