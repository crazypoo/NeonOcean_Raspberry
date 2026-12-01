"""Validate real scale_region_test.gd evidence, never grant a capacity increase."""
import json
import math
import sys
from pathlib import Path

PREFIX = "SCALE_EVIDENCE "

def require(ok, message):
    if not ok:
        raise ValueError(message)

def number(value):
    return type(value) in (float, int) and math.isfinite(value)

def gate_valid(gate):
    if not isinstance(gate, dict) or gate.get("passed") is not True:
        return False
    pools=gate.get("poolChecks", {})
    if not isinstance(pools, dict) or not {"digest","gut","mineral","stock","detritus","five"} <= pools.keys():
        return False
    def pair(residual,tolerance):
        return number(residual) and number(tolerance) and tolerance>=0 and abs(residual)<=tolerance
    return (pair(gate.get("residual"),gate.get("tolerance"))
            and all(isinstance(row,dict) and pair(row.get("residual"),row.get("tolerance")) for row in pools.values()))

def validate(text, backend):
    records={}
    for line in text.splitlines():
        if line.startswith(PREFIX):
            row=json.loads(line[len(PREFIX):])
            case=row.get("case")
            require(case in ("event_parity","living_lod") and case not in records,"duplicate or unknown evidence")
            require(row.get("backend")==backend and row.get("passed") is True and gate_valid(row.get("gate")),"backend/strict gate")
            records[case]=row
    require(set(records)=={"event_parity","living_lod"} and "SCALE spatial/observation/conservation: PASS" in text,"incomplete execution evidence")
    e=records["event_parity"]["receipts"]
    require(e.get("duplicateClaims")==0 and e.get("overflow")==0,"duplicate/fallback")
    require(number(e.get("excretionDue")) and e.get("excretionDue")==e.get("excretionProcessed"),"missing deadline")
    require(number(e.get("scavengeCommits")) and e["scavengeCommits"]>0 and number(e.get("excretionReleased")) and e["excretionReleased"]>0,"no actual settlement")
    require(e["excretionDue"]==e["excretionInitialized"]+e["excretionReleased"],"receipt partition")
    l=records["living_lod"]
    require(l.get("population")==4 and set(l.get("tiers",[]))=={"0","1","2","3"} and l.get("constraintsValid") is True,"incomplete LOD coverage")
    c=l["clock"]
    require(c.get("passed") is True and c.get("checkedTicks")==360,"clock audit")
    require(all(number(c.get(k)) and 0<=c[k]<=c["tolerance"] for k in ("maxLifeError","maxEcologyError")),"clock residual")
    return {"backend":backend,"functionalRegression":"passed","population":4,"scale200Release":"not_certified"}

if __name__=="__main__":
    print(json.dumps(validate(Path(sys.argv[1]).read_text(),sys.argv[2]),sort_keys=True))
