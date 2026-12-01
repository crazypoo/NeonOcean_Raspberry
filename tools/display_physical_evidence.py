"""Read-only running-device evidence; never certifies a physical panel from software alone."""
import argparse
import json
import math
import os
import platform
import time
from pathlib import Path
from deployment.display_probe import inventory, session_outputs, spi_inventory
from deployment.diagnostics import safe_health
from tools.display_evidence import MATRIX, digest, png_info

def collect(runtime,case,duration=30,clock=time.monotonic,sleep=time.sleep,health=safe_health):
    if case not in MATRIX or not 10<=duration<=300: raise ValueError("case/duration")
    started=clock()
    records=[]
    while True:
        row=health(Path(runtime)/"health.json")
        if row.get("stale") is False and (not records or row.get("timestamp")!=records[-1].get("timestamp")):
            records.append(row)
        if clock()-started>=duration: break
        sleep(1)
    return records

def report(case,rows,drm,session,spi,sha,photos=()):
    expected=list(MATRIX[case])
    active=[]
    for output in session.get("outputs",[]):
        if output.get("connected") is True and isinstance(output.get("activeMode"),str):
            try: active.append([int(n) for n in output["activeMode"].split("x")])
            except ValueError: pass
    valid=[]
    for row in rows:
        display=row.get("displayV1",{})
        if display.get("world")==[1280,720] and display.get("headless") is False and row.get("stale") is False and display.get("renderSuspended") is not True and type(row.get("fps")) in (int,float) and math.isfinite(row["fps"]) and row["fps"]>0:
            valid.append(row)
    ticks=[row.get("completedSimSteps") for row in valid]
    progress=len(ticks)>=2 and all(type(n) in (int,float) and math.isfinite(n) for n in ticks) and all(a<=b for a,b in zip(ticks,ticks[1:])) and ticks[-1]>ticks[0]
    telemetry_ok=len(valid)>=5 and len(valid)==len(rows) and progress and all(row.get("saveErrors")==0 for row in valid)
    return {"version":1,"sourceCommit":sha,"case":f"DISPLAY-{case:03d}","expectedOutput":expected,"evidenceClass":"physical_candidate_unverified","architecture":platform.machine(),"drm":drm,"session":session,"spi":spi,"reportedActiveModes":active,"sessionModeMatches":expected in active,"telemetry":valid,"telemetryChecksPassed":telemetry_ok,"simulationProgress":progress,"operatorPhotos":[{"file":Path(p).name,"sha256":digest(Path(p)),"dimensions":png_info(Path(p))} for p in photos],"physicalAcceptance":"manual_review_required","touchAcceptance":"manual_review_required","performanceCertified":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runtime",type=Path,required=True,help="Existing private supervisor runtime containing health.json")
    p.add_argument("--case",type=int,choices=list(MATRIX),required=True)
    p.add_argument("--duration",type=int,default=30)
    p.add_argument("--sha",required=True,help="Exact installed source commit, not a guessed release SHA")
    p.add_argument("--photo",type=Path,action="append",default=[],help="Operator-provided PNG of physical panel; never auto-certified")
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    import re
    if not re.fullmatch(r"[0-9a-f]{40}",args.sha): p.error("invalid source commit")
    if len(args.photo)>8: p.error("maximum eight photos")
    rows=collect(args.runtime,args.case,args.duration)
    evidence=report(args.case,rows,inventory(),session_outputs(),spi_inventory(),args.sha,args.photo)
    with args.output.open("x") as stream: json.dump(evidence,stream,indent=2)
    print("Physical candidate evidence written; manual panel, touch, and thermal review required.")
if __name__=="__main__": main()
