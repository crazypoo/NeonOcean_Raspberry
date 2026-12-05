"""DISPLAY-031..040: validate graphical fixtures separately from physical acceptance."""
import argparse
import hashlib
import json
import math
import re
import struct
import zlib
from pathlib import Path

MATRIX={31:(480,320),32:(800,480),33:(1024,600),34:(1280,720),35:(1920,1080),36:(2560,1080),37:(1080,1920),38:(3840,2160)}
PREFIX="DISPLAY_EVIDENCE "

def require(ok,message):
    if not ok: raise ValueError(message)

def positive(n):
    return type(n) in (int,float) and math.isfinite(n) and n>0

def png_info(path):
    with path.open("rb") as f: data=f.read(64*1024*1024+1)
    require(45<=len(data)<=64*1024*1024 and data[:8]==b"\x89PNG\r\n\x1a\n","PNG signature/size")
    offset=8
    dimensions=None
    has_idat=False
    while offset+12<=len(data):
        size=struct.unpack_from(">I",data,offset)[0]
        end=offset+12+size
        require(end<=len(data),"truncated PNG chunk")
        kind=data[offset+4:offset+8]
        payload=data[offset+8:end-4]
        require(zlib.crc32(kind+payload)==struct.unpack_from(">I",data,end-4)[0],"PNG CRC")
        if offset==8:
            require(kind==b"IHDR" and size==13,"PNG IHDR")
            dimensions=list(struct.unpack_from(">II",payload))
            require(all(0<n<=16384 for n in dimensions),"PNG dimensions")
        elif kind==b"IHDR":
            raise ValueError("duplicate PNG IHDR")
        elif kind==b"IDAT":
            has_idat=has_idat or size>0
        elif kind==b"IEND":
            require(size==0 and end==len(data) and has_idat,"invalid PNG end")
            return dimensions
        offset=end
    raise ValueError("incomplete PNG")

def digest(path):
    with path.open("rb") as f:
        if hasattr(hashlib,"file_digest"):
            return hashlib.file_digest(f,"sha256").hexdigest()
        value=hashlib.sha256()
        for chunk in iter(lambda:f.read(1024*1024),b""):
            value.update(chunk)
        return value.hexdigest()

def validate_case(folder,case):
    folder=Path(folder)
    log=(folder/"run.log").read_text()
    require(not re.search(r"SCRIPT ERROR|Parse Error|^ERROR:",log,re.M),"engine errors")
    require("DISPLAY graphical matrix: PASS" in log,"no completion marker")
    rows={}
    for line in log.splitlines():
        if not line.startswith(PREFIX): continue
        row=json.loads(line[len(PREFIX):])
        orientation=row.get("orientation")
        require(type(orientation) is int and orientation in (0,1,2) and orientation not in rows,"orientation coverage")
        require(row.get("window")==list(MATRIX[case]),"wrong window")
        require(row.get("render")==([640,360] if orientation==0 else [360,640]),"internal render size")
        require(row.get("backend") in ("X11","Wayland","x11","wayland") and isinstance(row.get("renderer"),str) and bool(row["renderer"]),"graphical backend")
        require(all(row.get(k) is True for k in ("passed","touchTransform","frameAcknowledged")),"geometry or render failure")
        require(type(row.get("steps")) is int and row["steps"]>0 and row.get("samples")==80,"simulation/frame evidence")
        require(all(positive(row.get(k)) for k in ("p50Ms","p95Ms","maxMs")) and row["p50Ms"]<=row["p95Ms"]<=row["maxMs"],"frame metrics")
        filename=f"rotation-{orientation}.png"
        require(row.get("screenshot")==filename,"screenshot identity")
        path=folder/filename
        require(png_info(path)==row.get("image"),"PNG size mismatch")
        row["sha256"]=digest(path)
        rows[orientation]=row
    require(set(rows)=={0,1,2},"missing rotations")
    return {"task":f"DISPLAY-{case:03d}","window":list(MATRIX[case]),"evidenceClass":"virtual_graphical","physicalAcceptance":"pending","rotations":[rows[k] for k in sorted(rows)]}

def validate(root,sha):
    require(re.fullmatch(r"[0-9a-f]{40}",sha) is not None,"source commit")
    rows=[validate_case(Path(root)/str(case),case) for case in MATRIX]
    return {"version":1,"sourceCommit":sha,"evidenceClass":"virtual_graphical","cases":rows,"virtualMatrix":"passed","DISPLAY-039":"synthetic_transform_only","DISPLAY-040":"virtual_report_generated","physicalAcceptance":"pending","piPerformanceCertified":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("--sha",required=True)
    a=p.parse_args()
    report=validate(a.root,a.sha)
    (a.root/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("DISPLAY virtual matrix: PASS; physical acceptance remains pending")

if __name__=="__main__": main()
