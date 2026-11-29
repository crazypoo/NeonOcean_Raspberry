"""Read-only release acceptance audit. Does not sign, publish or change a release.

Hardware evidence and human check attestations are local evidence, not cryptographic
proof of physical testing. CI conclusions are queried from GitHub for exact commits.
"""
import argparse
import json
import math
import re
import subprocess
from pathlib import Path
from .soak_test import Monitor,number

PI_WORKFLOWS={"Python protocol and OTA tests","Godot headless resource regression",
              "Native motion GDExtension","Regional food web regression","Natural ecology reduced-cadence soak"}
IOS_WORKFLOWS={"Hybrid policy Swift 6.2"}
MANUAL={"hdmi_800x480","ble_owner_binding","lan_authenticated_transport","feeding",
        "world_switch","world_restart","signed_resource_ota","signed_software_ota_rollback","power_loss_recovery"}

def require(ok,message):
    if not ok: raise ValueError(message)

def sha(value):
    require(isinstance(value,str) and re.fullmatch(r"[0-9a-f]{40}",value),"exact commit SHA required")
    return value

def hardware(path,commit,board):
    # Stream evidence: no unbounded memory or acceptance based on summary alone.
    path=Path(path)
    require(path.stat().st_size<=128*1024*1024,"hardware evidence too large")
    with path.open(encoding="utf-8") as handle:
        header=json.loads(next(handle))
        require(header.get("schemaVersion")==2 and header.get("buildCommit")==commit and header.get("board")==board,"hardware candidate mismatch")
        hours,interval,fps,dropped=[number(header,k) for k in ("requestedHours","intervalSeconds","minFPS","maxDroppedSeconds")]
        require(None not in (hours,interval,fps,dropped) and 72<=hours<=168 and 3<=interval<=60 and 20<=fps<=60 and 0<=dropped<=60,"hardware acceptance policy")
        monitor=Monitor(fps,dropped)
        previous=None
        count=0
        summary=None
        for line in handle:
            require(len(line)<=32768,"hardware evidence row too large")
            row=json.loads(line)
            require(isinstance(row,dict) and summary is None,"hardware evidence order")
            if row.get("summary") is True:
                summary=row
                continue
            elapsed=number(row,"elapsedSeconds")
            require(elapsed is not None and elapsed>=0 and (elapsed<=interval if previous is None else 0<elapsed-previous<=interval*2),"hardware sample gap")
            require(row.get("failures")==[] and not monitor.check(row),"hardware sample failed")
            previous=elapsed
            count+=1
        require(summary is not None and count>0 and summary.get("passed") is True and summary.get("durationQualified") is True and summary.get("failedSamples")==0 and summary.get("samples")==count,"hardware summary incomplete")
        elapsed=number(summary,"elapsedSeconds")
        require(elapsed is not None and elapsed>=hours*3600 and 0<=elapsed-previous<=interval*2 and count>=math.floor(hours*3600/interval)-1,"hardware duration incomplete")
        return {"hours":elapsed/3600,"samples":count}

def ci(repo,commit,required):
    raw=subprocess.check_output(["gh","api",f"repos/{repo}/actions/runs?head_sha={sha(commit)}&per_page=100"],text=True,timeout=30)
    data=json.loads(raw)
    selected={}
    for row in data["workflow_runs"]:
        if row.get("head_sha")!=commit or row.get("name") not in required: continue
        old=selected.get(row["name"])
        if old is None or (row["id"],row.get("run_attempt",1))>(old["id"],old.get("run_attempt",1)):
            selected[row["name"]]=row
    require(set(selected)==required,"required CI runs missing")
    require(all(row.get("status")=="completed" and row.get("conclusion")=="success" for row in selected.values()),"required CI not green")
    return {name:row["id"] for name,row in selected.items()}

def audit(pi,ios,board,log,manual):
    sha(pi);sha(ios)
    require(isinstance(board,str) and 1<=len(board.strip())<=200,"board required")
    raw=json.loads(Path(manual).read_text(encoding="utf-8"))
    require(raw.get("raspberryCommit")==pi and raw.get("iosCommit")==ios and raw.get("board")==board,"manual candidate mismatch")
    checks=raw.get("checks")
    require(isinstance(checks,dict) and set(checks)==MANUAL and all(x is True for x in checks.values()),"physical interaction checks incomplete")
    evidence=hardware(log,pi,board)
    return {"passed":True,"raspberryCommit":pi,"iosCommit":ios,"board":board,"hardware":evidence,
            "raspberryCI":ci("crazypoo/NeonOcean_Raspberry",pi,PI_WORKFLOWS),
            "iosCI":ci("crazypoo/NeonOcean_iOS",ios,IOS_WORKFLOWS),
            "manualChecksAttested":sorted(MANUAL)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("raspberry-commit","ios-commit","board","hardware-log","manual-checks"):
        p.add_argument("--"+name,required=True)
    a=p.parse_args()
    try:
        print(json.dumps(audit(a.raspberry_commit,a.ios_commit,a.board,a.hardware_log,a.manual_checks),indent=2))
    except (OSError,ValueError,KeyError,TypeError,StopIteration,subprocess.SubprocessError) as exc:
        print(json.dumps({"passed":False,"reason":str(exc)}))
        return 1
    return 0
if __name__=="__main__":
    raise SystemExit(main())
