"""Local evidence checker, not an automated claim of physical device acceptance."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from tools.observe_soak import evaluate

CASES=(
    "pi_keyboard_all_actions","pi_orca_names_focus_activation","pi_touch_480x320",
    "pi_large_display","pi_sleep_resume_ecology","pi_pairing_and_world_switch_fence",
    "pi_photo_timeline_privacy","ios_small_dynamic_type_voiceover",
    "ios_large_dynamic_type_voiceover","ios_ble_follow_render_receipt",
    "ios_wifi_follow_render_receipt","ios_owner_guest_isolation",
    "ios_roster_history_world_switch","ios_growth_migration_occurrence_decision",
    "ios_child_diary_science_archive","ios_background_reconnect",
)
SHA=re.compile(r"[a-f0-9]{40}\Z")

def template():
    return {"version":1,"raspberryRevision":None,"iosRevision":None,"board":None,
            "smallIOS":{"model":None,"os":None},"largeIOS":{"model":None,"os":None},
            "cases":{k:{"status":"pending","evidence":None,"note":None} for k in CASES}}

def bounded_file(root,name,maximum):
    if not isinstance(name,str) or not name or Path(name).is_absolute(): raise ValueError("relative evidence path required")
    path=(root/name).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size>maximum or path.stat().st_size==0:
        raise ValueError("evidence missing or outside folder")
    return path.read_bytes()

def verify(manifest,root,summary,sample_bytes):
    failures=[]
    root=Path(root).resolve()
    if not isinstance(manifest,dict) or manifest.get("version")!=1: return {"pass":False,"failures":["manifest version"]}
    for key in ("raspberryRevision","iosRevision"):
        if not isinstance(manifest.get(key),str) or not SHA.fullmatch(manifest[key]): failures.append(key)
    board=manifest.get("board")
    if not isinstance(board,str) or not board.startswith("Raspberry Pi"): failures.append("physical Pi board")
    devices=[]
    for key in ("smallIOS","largeIOS"):
        d=manifest.get(key)
        if not isinstance(d,dict): failures.append(key);continue
        model,os=d.get("model"),d.get("os")
        if not isinstance(model,str) or not model.strip() or not isinstance(os,str) or not re.fullmatch(r"\d+(?:\.\d+){0,2}",os) or int(os.split(".")[0])<17:
            failures.append(key)
        else: devices.append(model)
    if len(devices)==2 and devices[0]==devices[1]: failures.append("distinct small/large devices")
    cases=manifest.get("cases")
    if not isinstance(cases,dict) or set(cases)!=set(CASES): failures.append("exact case set");cases={}
    for name in CASES:
        row=cases.get(name)
        if not isinstance(row,dict) or row.get("status")!="pass" or not isinstance(row.get("note"),str) or not row["note"].strip():
            failures.append(name+": pending or failed");continue
        try:
            raw=bounded_file(root,row.get("evidence"),16*1024*1024)
            if hashlib.sha256(raw).hexdigest()!=row.get("sha256"): failures.append(name+": evidence digest")
        except (OSError,ValueError,TypeError): failures.append(name+": missing evidence")
    try:
        if not isinstance(summary,dict) or summary.get("version")!=1 or summary.get("source")!="physical_renderer_health" or summary.get("pass") is not True:
            raise ValueError("soak not passed")
        p=summary.get("provenance",{})
        if p.get("revision")!=manifest.get("raspberryRevision") or p.get("board")!=board:
            raise ValueError("soak build or board mismatch")
        if hashlib.sha256(sample_bytes).hexdigest()!=summary.get("samplesSha256"): raise ValueError("sample digest mismatch")
        if len(sample_bytes)>64*1024*1024: raise ValueError("sample file too large")
        rows=[json.loads(line) for line in sample_bytes.splitlines()]
        # Never accept a shortened or relaxed soak for release acceptance.
        replay=evaluate(rows)
        if not replay["pass"]: failures.extend("soak: "+x for x in replay["failures"])
    except (ValueError,TypeError,KeyError,AttributeError): failures.append("invalid soak evidence")
    return {"pass":not failures,"failures":failures,"manualAttestationRequired":True,
            "note":"Evidence consistency only; a human must confirm actual hardware observations."}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="op",required=True)
    t=sub.add_parser("template");t.add_argument("output",type=Path)
    v=sub.add_parser("verify")
    for key in ("manifest","summary","samples","output"): v.add_argument("--"+key,type=Path,required=True)
    args=p.parse_args()
    if args.op=="template":
        with args.output.open("x") as f: json.dump(template(),f,indent=2)
        return
    try:
        root=args.manifest.parent.resolve()
        manifest=json.loads(bounded_file(root,args.manifest.name,131072))
        summary=json.loads(bounded_file(root,str(args.summary.resolve().relative_to(root)),131072))
        raw=bounded_file(root,str(args.samples.resolve().relative_to(root)),64*1024*1024)
        result=verify(manifest,root,summary,raw)
    except (OSError,ValueError,TypeError): result={"pass":False,"failures":["invalid evidence files"]}
    with args.output.open("x") as f: json.dump(result,f,indent=2)
    print(json.dumps(result))
    raise SystemExit(0 if result["pass"] else 1)

if __name__=="__main__": main()
