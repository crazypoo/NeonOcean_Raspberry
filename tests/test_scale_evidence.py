import copy
import json
import unittest
from tools.scale_evidence import validate

def fixture():
    gate={"passed":True,"residual":0.001,"tolerance":0.005,"poolChecks":{key:{"residual":0.0,"tolerance":0.002} for key in ("digest","gut","mineral","stock","detritus","five")}}
    a={"case":"event_parity","backend":"1","passed":True,"gate":copy.deepcopy(gate),"receipts":{"duplicateClaims":0,"overflow":0,"excretionDue":5,"excretionProcessed":5,"excretionInitialized":2,"excretionReleased":3,"scavengeCommits":9}}
    b={"case":"living_lod","backend":"1","passed":True,"gate":copy.deepcopy(gate),"population":4,"tiers":["0","1","2","3"],"constraintsValid":True,"clock":{"passed":True,"checkedTicks":360,"maxLifeError":1e-8,"maxEcologyError":1e-8,"tolerance":1e-6}}
    return [a,b]

def log(rows):
    return "\n".join(["SCALE_EVIDENCE "+json.dumps(row) for row in rows]+["SCALE spatial/observation/conservation: PASS"])

class ScaleEvidenceTest(unittest.TestCase):
    def test_good_is_not_release(self):
        self.assertEqual(validate(log(fixture()),"1")["scale200Release"],"not_certified")

    def test_fail_closed(self):
        for change in ("missing","duplicate","backend","gate","residual","pool","due","claims","release","tier","clock","population"):
            with self.subTest(change=change):
                rows=fixture()
                a,b=rows
                if change=="missing": rows.pop()
                elif change=="duplicate": rows.append(copy.deepcopy(a))
                elif change=="backend": a["backend"]="0"
                elif change=="gate": a["gate"]["passed"]=False
                elif change=="residual": a["gate"]["residual"]=0.1
                elif change=="pool": a["gate"]["poolChecks"].pop("gut")
                elif change=="due": a["receipts"]["excretionProcessed"]=4
                elif change=="claims": a["receipts"]["duplicateClaims"]=1
                elif change=="release": a["receipts"]["excretionReleased"]=0
                elif change=="tier": b["tiers"].pop()
                elif change=="clock": b["clock"]["maxLifeError"]=0.1
                elif change=="population": b["population"]=200
                with self.assertRaises(ValueError):
                    validate(log(rows),"1")
